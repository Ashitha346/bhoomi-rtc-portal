import os
import sys
import time
import logging
from logging.handlers import RotatingFileHandler
import argparse
import threading
import subprocess
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Any

from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError

from backend.app.database import SessionLocal
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.processing_job import ProcessingJob, JobStatus
from backend.app.models.ocr_result import OCRResult
from backend.app.models.rtc_record import RTCRecord, RTCLandowner, RTCCrop
from backend.app.models.cadastral_map import CadastralMap, CadastralParcel
from backend.app.models.agreement_of_sale import AgreementOfSaleRecord
from backend.app.models.document_field import DocumentField
from backend.app.models.audit_log import AuditLog
from backend.app.services.image_preprocessing import load_document_pages, preprocess_image
from backend.app.services.ocr_service import run_page_ocr, normalize_ocr_language
from backend.app.services.extraction_service import RTCExtractor
from backend.app.services.cadastral_extraction_service import (
    preprocess_cadastral_map,
    extract_parcel_geometries,
    CadastralExtractor,
)
from backend.app.services.agreement_extraction_service import (
    AgreementOfSaleExtractor,
    associate_agreement_with_land_records,
)
from backend.app.services.document_classifier import classify_document_type
from backend.app.services.audit_service import log_audit

logger = logging.getLogger("bhoomi.worker")

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_WORKER_LOG_PATH = os.path.join(_PROJECT_ROOT, "backend", "storage", "ocr_worker.log")

_worker_lock = threading.Lock()
_worker_thread: Optional[threading.Thread] = None
_supervisor_thread: Optional[threading.Thread] = None
_worker_proc: Optional[subprocess.Popen] = None
_stop_event = threading.Event()
_wakeup_event = threading.Event()
_worker_state: Dict[str, Any] = {
    "mode": "stopped",
    "running": False,
    "pid": None,
    "restarts": 0,
    "started_at": None,
    "jobs_processed": 0,
    "jobs_failed": 0,
    "current_job_id": None,
    "last_poll_at": None,
    "last_error": None,
}


def configure_worker_logging(level: int = logging.INFO) -> None:
    """Ensure worker and OCR loggers emit timestamped diagnostics to stdout and rotating log file."""
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    os.makedirs(os.path.dirname(_WORKER_LOG_PATH), exist_ok=True)
    for name in ("bhoomi.worker", "bhoomi.ocr"):
        target_logger = logging.getLogger(name)
        target_logger.setLevel(level)
        if not target_logger.handlers:
            stream_handler = logging.StreamHandler(sys.stdout)
            stream_handler.setFormatter(formatter)
            target_logger.addHandler(stream_handler)

            try:
                file_handler = RotatingFileHandler(
                    _WORKER_LOG_PATH,
                    maxBytes=5 * 1024 * 1024,
                    backupCount=3,
                    encoding="utf-8",
                )
                file_handler.setFormatter(formatter)
                target_logger.addHandler(file_handler)
            except Exception:
                pass
            target_logger.propagate = False


def wake_worker() -> None:
    """Wake the embedded background OCR worker immediately when new work is queued."""
    _wakeup_event.set()


def get_worker_status() -> Dict[str, Any]:
    """Return a snapshot of the background OCR worker's live runtime state."""
    status = dict(_worker_state)
    proc = _worker_proc
    if proc is not None:
        alive = proc.poll() is None
        status["running"] = alive
        status["pid"] = proc.pid if alive else None
    return status


def _get_document_ocr_language(db: Session, document_id: str) -> str:
    """Resolve the requested OCR language from the document's upload audit record, defaulting to 'ka+en'."""
    try:
        logs = (
            db.query(AuditLog)
            .filter(AuditLog.action == "DOCUMENT_UPLOADED")
            .order_by(AuditLog.created_at.desc())
            .all()
        )
        for entry in logs:
            details = entry.details or {}
            if str(details.get("document_id")) == str(document_id):
                return normalize_ocr_language(details.get("ocr_language"))
    except Exception:
        logger.exception("Failed to read ocr_language for document %s; falling back to 'ka+en'.", document_id)
    return "ka+en"


def recover_pending_and_stale_jobs(
    db: Session,
    stale_after_seconds: int = 600,
    include_all_processing: bool = False,
) -> Dict[str, int]:
    """Ensure no uploaded OCR_PENDING documents lack a PENDING job and recover stale interrupted PROCESSING jobs."""
    recovered_stale = 0
    failed_stale = 0
    queued_orphans = 0
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=stale_after_seconds)

    # 1. Recover interrupted / stale PROCESSING jobs
    processing_jobs = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.status == JobStatus.PROCESSING)
        .all()
    )
    for job in processing_jobs:
        started_at = job.started_at
        if started_at is not None and started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=timezone.utc)
        is_stale = include_all_processing or (started_at is None) or (started_at <= cutoff)
        if not is_stale:
            continue

        doc = db.query(Document).filter(Document.id == job.document_id).first()
        if job.attempts < job.max_attempts:
            job.status = JobStatus.PENDING
            job.error_message = "Recovered stale OCR job after worker interruption."
            if doc and doc.processing_status == ProcessingStatus.OCR_PROCESSING:
                doc.processing_status = ProcessingStatus.OCR_PENDING
            recovered_stale += 1
            logger.warning(
                "Recovered stale job %s (document=%s, attempts=%s/%s) back to PENDING.",
                job.id,
                job.document_id,
                job.attempts,
                job.max_attempts,
            )
        else:
            job.status = JobStatus.FAILED
            job.error_message = "OCR job exceeded max attempts after worker interruption."
            if doc:
                doc.processing_status = ProcessingStatus.PROCESSING_FAILED
                doc.verification_status = VerificationStatus.FAILED
            failed_stale += 1
            logger.error(
                "Marked stale job %s (document=%s) as FAILED after %s attempts.",
                job.id,
                job.document_id,
                job.attempts,
            )
            if doc:
                log_audit(
                    db=db,
                    action="OCR_FAILED",
                    employee_id=doc.uploaded_by_id,
                    employee_code_attempted=doc.uploaded_by.employee_id if doc.uploaded_by else None,
                    details={
                        "document_id": doc.id,
                        "job_id": job.id,
                        "error": job.error_message,
                    },
                )

    # 2. Enqueue missing ProcessingJob rows for any stuck OCR_PENDING or UPLOADED documents
    pending_docs = (
        db.query(Document)
        .filter(Document.processing_status.in_([ProcessingStatus.OCR_PENDING, ProcessingStatus.UPLOADED]))
        .all()
    )
    for doc in pending_docs:
        active_job = (
            db.query(ProcessingJob)
            .filter(
                ProcessingJob.document_id == doc.id,
                ProcessingJob.status.in_([JobStatus.PENDING, JobStatus.PROCESSING]),
            )
            .first()
        )
        if not active_job:
            if doc.processing_status == ProcessingStatus.UPLOADED:
                doc.processing_status = ProcessingStatus.OCR_PENDING
            new_job = ProcessingJob(
                document_id=doc.id,
                status=JobStatus.PENDING,
                attempts=0,
            )
            db.add(new_job)
            queued_orphans += 1
            logger.info(
                "Created missing PENDING processing job for stranded document %s (%s).",
                doc.id,
                doc.original_filename,
            )

    if recovered_stale or failed_stale or queued_orphans:
        db.commit()

    return {
        "recovered_stale": recovered_stale,
        "failed_stale": failed_stale,
        "queued_orphans": queued_orphans,
    }


def retry_failed_job(db: Session, document_id: str, force: bool = False) -> Optional[ProcessingJob]:
    """Safely re-queue a failed document for OCR processing."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        return None

    active_job = (
        db.query(ProcessingJob)
        .filter(
            ProcessingJob.document_id == doc.id,
            ProcessingJob.status.in_([JobStatus.PENDING, JobStatus.PROCESSING]),
        )
        .first()
    )
    if active_job:
        if (
            active_job.status == JobStatus.PENDING
            and doc.processing_status == ProcessingStatus.PROCESSING_FAILED
        ):
            doc.processing_status = ProcessingStatus.OCR_PENDING
            db.commit()
            db.refresh(active_job)
        wake_worker()
        return active_job

    latest_failed = (
        db.query(ProcessingJob)
        .filter(
            ProcessingJob.document_id == doc.id,
            ProcessingJob.status == JobStatus.FAILED,
        )
        .order_by(ProcessingJob.scheduled_at.desc())
        .first()
    )
    if latest_failed and not force and latest_failed.attempts >= latest_failed.max_attempts:
        return None

    doc.processing_status = ProcessingStatus.OCR_PENDING
    if latest_failed and not force:
        latest_failed.status = JobStatus.PENDING
        latest_failed.error_message = None
        latest_failed.started_at = None
        latest_failed.completed_at = None
        db.commit()
        db.refresh(latest_failed)
        wake_worker()
        return latest_failed

    retry_job = ProcessingJob(
        document_id=doc.id,
        status=JobStatus.PENDING,
        attempts=0,
    )
    db.add(retry_job)
    db.commit()
    db.refresh(retry_job)
    wake_worker()
    return retry_job


def process_single_job(db: Session, job: ProcessingJob) -> bool:
    """Process a single OCR and extraction job through the complete pipeline."""
    doc: Optional[Document] = db.query(Document).filter(Document.id == job.document_id).first()
    if not doc:
        job.status = JobStatus.FAILED
        job.error_message = f"Associated document {job.document_id} not found."
        db.commit()
        logger.error("Job %s failed: associated document %s not found.", job.id, job.document_id)
        return False

    # Prevent duplicate concurrent processing of the same document
    other_active = (
        db.query(ProcessingJob)
        .filter(
            ProcessingJob.document_id == doc.id,
            ProcessingJob.id != job.id,
            ProcessingJob.status == JobStatus.PROCESSING,
        )
        .first()
    )
    if other_active:
        logger.warning(
            "Skipping job %s: document %s is already being processed by job %s.",
            job.id,
            doc.id,
            other_active.id,
        )
        return False

    # Avoid overwriting documents that already finished OCR and were not returned to OCR_PENDING
    if doc.processing_status in {
        ProcessingStatus.EXTRACTION_COMPLETED,
        ProcessingStatus.PENDING_VERIFICATION,
        ProcessingStatus.UNDER_VERIFICATION,
        ProcessingStatus.VERIFIED,
    }:
        logger.info(
            "Marking redundant job %s COMPLETED because document %s is already at %s.",
            job.id,
            doc.id,
            doc.processing_status.value,
        )
        job.status = JobStatus.COMPLETED
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
        return True

    try:
        # 1. Update status to OCR_PROCESSING
        job.status = JobStatus.PROCESSING
        job.started_at = datetime.now(timezone.utc)
        job.attempts += 1
        job.error_message = None
        doc.processing_status = ProcessingStatus.OCR_PROCESSING
        db.commit()

        ocr_language = _get_document_ocr_language(db, doc.id)
        logger.info(
            "[Stage 1/5] Processing OCR started | doc=%s file=%s job=%s attempt=%s/%s lang=%s",
            doc.id,
            doc.original_filename,
            job.id,
            job.attempts,
            job.max_attempts,
            ocr_language,
        )

        # Audit log OCR start
        log_audit(
            db=db,
            action="OCR_STARTED",
            employee_id=doc.uploaded_by_id,
            employee_code_attempted=doc.uploaded_by.employee_id if doc.uploaded_by else None,
            details={
                "document_id": doc.id,
                "job_id": job.id,
                "filename": doc.original_filename,
                "ocr_language": ocr_language,
                "attempt": job.attempts,
            },
        )

        # 2. Render document pages and determine document routing ('RTC' vs 'CADASTRAL_MAP')
        raw_pages = load_document_pages(doc.storage_path)
        logger.info("[Stage 2/5] Loaded %s page(s) from %s", len(raw_pages), doc.storage_path)

        effective_type = (doc.document_type or "RTC").strip().upper()
        if effective_type == "AUTO" and raw_pages:
            first_prep, _ = preprocess_cadastral_map(raw_pages[0][1], language=ocr_language)
            first_ocr = run_page_ocr(first_prep, page_number=1, language=ocr_language)
            detected_type, cls_conf, cls_ev = classify_document_type(
                filename=doc.original_filename,
                ocr_text=first_ocr.get("raw_text", ""),
                image=raw_pages[0][1],
            )
            doc.document_type = detected_type
            effective_type = detected_type
            db.commit()
            logger.info(
                "[Stage 2/5] Auto-classified document %s as %s (conf=%.2f, evidence=%s)",
                doc.id,
                detected_type,
                cls_conf,
                cls_ev,
            )
            log_audit(
                db=db,
                action="DOCUMENT_AUTO_CLASSIFIED",
                employee_id=doc.uploaded_by_id,
                employee_code_attempted=doc.uploaded_by.employee_id if doc.uploaded_by else None,
                details={
                    "document_id": doc.id,
                    "detected_type": detected_type,
                    "confidence": cls_conf,
                    "evidence": cls_ev,
                },
            )

        page_ocr_results: List[Dict[str, Any]] = []
        preprocessed_pages: List[tuple] = []

        # Clear any prior OCR results if re-running
        db.query(OCRResult).filter(OCRResult.document_id == doc.id).delete()
        db.commit()

        for page_num, page_img in raw_pages:
            # Route preprocessing cleanly by document type
            if effective_type == "CADASTRAL_MAP":
                preprocessed_img, metrics = preprocess_cadastral_map(page_img, language=ocr_language)
            else:
                preprocessed_img, metrics = preprocess_image(page_img, language=ocr_language)
            preprocessed_pages.append((page_num, preprocessed_img, metrics))
            logger.info(
                "[Stage 2/5] Preprocessed page %s/%s (%s) | doc=%s sharpness=%.2f steps=%s",
                page_num,
                len(raw_pages),
                effective_type,
                doc.id,
                metrics.get("sharpness_score", 0.0),
                metrics.get("preprocessing_applied", []),
            )

            # Language-aware OCR Execution (English / Kannada / Mixed)
            page_data = run_page_ocr(preprocessed_img, page_number=page_num, language=ocr_language)
            page_data["preprocessing_metrics"] = metrics
            page_ocr_results.append(page_data)
            logger.info(
                "[Stage 3/5] OCR recognized page %s/%s | doc=%s engine=%s detected_lang=%s tokens=%s conf=%.4f",
                page_num,
                len(raw_pages),
                doc.id,
                page_data.get("ocr_engine"),
                page_data.get("detected_language"),
                len(page_data.get("bounding_boxes", [])),
                page_data.get("overall_confidence", 0.0),
            )

            # Store in ocr_results table
            ocr_record = OCRResult(
                document_id=doc.id,
                page_number=page_num,
                raw_text=page_data["raw_text"],
                bounding_boxes=page_data["bounding_boxes"],
                detected_language=page_data["detected_language"],
                overall_confidence=page_data["overall_confidence"],
                ocr_engine=page_data.get("ocr_engine", "PaddleOCR"),
            )
            db.add(ocr_record)
        db.commit()

        # Clear prior extracted fields and structured domain records if re-running
        db.query(DocumentField).filter(DocumentField.document_id == doc.id).delete()
        old_rtc = db.query(RTCRecord).filter(RTCRecord.document_id == doc.id).first()
        if old_rtc:
            db.delete(old_rtc)
        old_cmap = db.query(CadastralMap).filter(CadastralMap.document_id == doc.id).first()
        if old_cmap:
            db.delete(old_cmap)
        old_ag = db.query(AgreementOfSaleRecord).filter(AgreementOfSaleRecord.document_id == doc.id).first()
        if old_ag:
            db.delete(old_ag)
        db.commit()

        if effective_type == "CADASTRAL_MAP":
            primary_img = preprocessed_pages[0][1]
            primary_metrics = preprocessed_pages[0][2]
            cv_res = extract_parcel_geometries(primary_img)
            cad_extractor = CadastralExtractor(page_ocr_results, cv_res, primary_img)
            cad_res = cad_extractor.extract_all()
            extraction_res = cad_res["fields"]
            meta = cad_res["map_metadata"]
            logger.info(
                "[Stage 4/5] Extracted Cadastral Map %s | parcels=%s status=%s overall_conf=%.4f",
                doc.id,
                meta["parcel_count"],
                meta["boundary_extraction_status"],
                meta["overall_confidence"],
            )

            field_names = []
            for key, field_info in extraction_res.items():
                field_names.append(key)
                db.add(
                    DocumentField(
                        document_id=doc.id,
                        field_key=key,
                        extracted_value=field_info.get("extracted_value"),
                        normalized_value=field_info.get("normalized_value"),
                        ocr_confidence=field_info.get("ocr_confidence", 0.0),
                        validation_confidence=field_info.get("validation_confidence", 0.0),
                        requires_human_review=field_info.get("requires_human_review", False),
                        bbox=field_info.get("bbox"),
                        page_number=field_info.get("page_number", 1),
                    )
                )

            cmap = CadastralMap(
                document_id=doc.id,
                district=meta.get("district"),
                taluk=meta.get("taluk"),
                hobli=meta.get("hobli"),
                village=meta.get("village"),
                scale_text=meta.get("scale_text"),
                north_arrow_detected=bool(meta.get("north_arrow_detected")),
                north_orientation_deg=meta.get("north_orientation_deg"),
                coordinate_system="IMAGE_LOCAL",
                image_width=meta.get("image_width"),
                image_height=meta.get("image_height"),
                page_number=1,
                parcel_count=meta.get("parcel_count", 0),
                overall_confidence=meta.get("overall_confidence"),
                ocr_confidence=meta.get("ocr_confidence"),
                geometry_confidence=meta.get("geometry_confidence"),
                boundary_extraction_status=meta.get("boundary_extraction_status", "UNRELIABLE"),
                geojson_feature_collection=meta.get("geojson_feature_collection"),
                roads=meta.get("roads"),
                water_bodies=meta.get("water_bodies"),
                annotations=meta.get("annotations"),
                warnings=meta.get("warnings"),
                processing_metrics=primary_metrics,
            )
            db.add(cmap)
            db.flush()

            for p in cad_res["parcels"]:
                db.add(
                    CadastralParcel(
                        cadastral_map_id=cmap.id,
                        parcel_index=p["parcel_index"],
                        survey_number=p.get("survey_number"),
                        hissa_number=p.get("hissa_number"),
                        label_text=p.get("label_text"),
                        area_text=p.get("area_text"),
                        area_acres=p.get("area_acres"),
                        area_guntas=p.get("area_guntas"),
                        pixel_area=p.get("pixel_area"),
                        perimeter_px=p.get("perimeter_px"),
                        geometry_geojson=p.get("geometry_geojson"),
                        geometry_wkt=p.get("geometry_wkt"),
                        centroid=p.get("centroid"),
                        bbox=p.get("bbox"),
                        ocr_confidence=p.get("ocr_confidence", 0.0),
                        geometry_confidence=p.get("geometry_confidence", 0.0),
                        is_valid_geometry=p.get("is_valid_geometry", False),
                        validation_notes=p.get("validation_notes"),
                        requires_human_review=p.get("requires_human_review", True),
                        is_verified=False,
                        adjacent_features=p.get("adjacent_features"),
                    )
                )
        elif effective_type == "AGREEMENT_OF_SALE":
            ag_extractor = AgreementOfSaleExtractor(page_ocr_results)
            ag_res = ag_extractor.extract_all()
            extraction_res = ag_res["fields"]
            rec_vals = ag_res["record_values"]
            logger.info(
                "[Stage 4/5] Extracted Agreement of Sale %s | overall_conf=%.4f",
                doc.id,
                ag_res["overall_confidence"],
            )

            field_names = []
            for key, field_info in extraction_res.items():
                field_names.append(key)
                db.add(
                    DocumentField(
                        document_id=doc.id,
                        field_key=key,
                        extracted_value=field_info.get("extracted_value"),
                        normalized_value=field_info.get("normalized_value"),
                        ocr_confidence=field_info.get("ocr_confidence", 0.0),
                        validation_confidence=field_info.get("validation_confidence", 0.0),
                        requires_human_review=field_info.get("requires_human_review", False),
                        bbox=field_info.get("bbox"),
                        page_number=field_info.get("page_number", 1),
                    )
                )

            ag_record = AgreementOfSaleRecord(
                document_id=doc.id,
                certificate_number=rec_vals.get("certificate_number"),
                certificate_issue_date=rec_vals.get("certificate_issue_date"),
                account_reference=rec_vals.get("account_reference"),
                unique_document_reference=rec_vals.get("unique_document_reference"),
                purchased_by=rec_vals.get("purchased_by"),
                description_of_document=rec_vals.get("description_of_document"),
                description=rec_vals.get("description"),
                consideration_price=rec_vals.get("consideration_price"),
                seller_name=rec_vals.get("seller_name"),
                buyer_name=rec_vals.get("buyer_name"),
                stamp_duty_paid_by=rec_vals.get("stamp_duty_paid_by"),
                stamp_duty_amount=rec_vals.get("stamp_duty_amount"),
                agreement_type=rec_vals.get("agreement_type"),
                agreement_date=rec_vals.get("agreement_date"),
                overall_confidence=ag_res.get("overall_confidence"),
                is_verified=False,
            )
            db.add(ag_record)
            db.flush()
            associate_agreement_with_land_records(db, ag_record)
        else:
            # 3. Structured RTC Field Extraction (6 field groups)
            extractor = RTCExtractor(page_ocr_results)
            extraction_res = extractor.extract_all()
            logger.info("[Stage 4/5] Extracted structured RTC fields for document %s.", doc.id)

            # Save document_fields
            field_names = []
            for key, field_info in extraction_res.items():
                field_names.append(key)
                doc_field = DocumentField(
                    document_id=doc.id,
                    field_key=key,
                    extracted_value=field_info.get("extracted_value"),
                    normalized_value=field_info.get("normalized_value"),
                    ocr_confidence=field_info.get("ocr_confidence", 0.0),
                    validation_confidence=field_info.get("validation_confidence", 0.0),
                    requires_human_review=field_info.get("requires_human_review", False),
                    bbox=field_info.get("bbox"),
                    page_number=field_info.get("page_number", 1),
                )
                db.add(doc_field)

            # Save rtc_records
            surv_data = extraction_res["survey_hissa"]
            extent_data = extraction_res["land_extent"]
            loc_data = extraction_res["location"]
            mut_data = extraction_res["mutation_number"]

            rtc_record = RTCRecord(
                document_id=doc.id,
                survey_number=surv_data.get("survey_number"),
                hissa_number=surv_data.get("hissa_number"),
                total_acres=extent_data.get("acres"),
                total_guntas=extent_data.get("guntas"),
                village=loc_data.get("village"),
                hobli=loc_data.get("hobli"),
                taluk=loc_data.get("taluk"),
                mutation_number=mut_data.get("mutation_number"),
            )
            db.add(rtc_record)
            db.flush()

            # Save rtc_landowners (Child table)
            owners_list = extraction_res["landowners"].get("owners_list", [])
            for idx, owner in enumerate(owners_list):
                db_owner = RTCLandowner(
                    rtc_record_id=rtc_record.id,
                    owner_name=owner["name"],
                    sequence_no=owner.get("sequence_no", idx + 1),
                )
                db.add(db_owner)

            # Save rtc_crops (Child table)
            crops_list = extraction_res["crops"].get("crops_list", [])
            for crop in crops_list:
                db_crop = RTCCrop(
                    rtc_record_id=rtc_record.id,
                    crop_name=crop["crop_name"],
                    cultivated_acres=crop.get("cultivated_acres"),
                    cultivated_guntas=crop.get("cultivated_guntas"),
                )
                db.add(db_crop)

        # 4. Status Transition: EXTRACTION_COMPLETED -> PENDING_VERIFICATION
        doc.processing_status = ProcessingStatus.EXTRACTION_COMPLETED
        db.commit()
        logger.info("[Stage 5/5] OCR Completed (EXTRACTION_COMPLETED) for document %s.", doc.id)

        doc.processing_status = ProcessingStatus.PENDING_VERIFICATION
        doc.verification_status = VerificationStatus.PENDING_VERIFICATION
        job.status = JobStatus.COMPLETED
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
        logger.info("[Stage 5/5] Transitioned document %s to PENDING_VERIFICATION (job=%s COMPLETED).", doc.id, job.id)

        # 5. Audit log OCR completion
        log_audit(
            db=db,
            action="OCR_COMPLETED",
            employee_id=doc.uploaded_by_id,
            employee_code_attempted=doc.uploaded_by.employee_id if doc.uploaded_by else None,
            details={
                "document_id": doc.id,
                "job_id": job.id,
                "fields_extracted": field_names,
                "pages_processed": len(raw_pages),
            },
        )
        return True

    except Exception as exc:
        logger.exception("OCR pipeline failed for document %s (job=%s): %s", doc.id, job.id, exc)
        db.rollback()
        # Mark job as failed and store error details
        job.status = JobStatus.FAILED
        job.error_message = str(exc)
        doc.processing_status = ProcessingStatus.PROCESSING_FAILED
        doc.verification_status = VerificationStatus.FAILED
        db.commit()

        log_audit(
            db=db,
            action="OCR_FAILED",
            employee_id=doc.uploaded_by_id,
            employee_code_attempted=doc.uploaded_by.employee_id if doc.uploaded_by else None,
            details={
                "document_id": doc.id,
                "job_id": job.id,
                "error": str(exc),
                "attempt": job.attempts,
            },
        )
        return False


def fetch_next_job(db: Session) -> Optional[ProcessingJob]:
    """Retrieve next PENDING job using FOR UPDATE SKIP LOCKED on PostgreSQL,
    falling back to standard select for SQLite test environments.
    """
    query = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.status == JobStatus.PENDING)
        .order_by(ProcessingJob.scheduled_at.asc())
    )
    try:
        # PostgreSQL supports SKIP LOCKED for safe concurrent workers
        return query.with_for_update(skip_locked=True).first()
    except OperationalError:
        # SQLite does not support SKIP LOCKED; fallback gracefully
        db.rollback()
        return query.first()


def _wait_or_stop(poll_interval: float) -> bool:
    """Wait up to poll_interval seconds or until woken/stopped. Return True if stop requested."""
    _wakeup_event.wait(timeout=poll_interval)
    _wakeup_event.clear()
    return _stop_event.is_set()


def run_worker(
    once: bool = False,
    poll_interval: float = 2.0,
    recover_all_processing_on_start: bool = False,
) -> int:
    """Run the OCR and extraction background worker loop."""
    configure_worker_logging()
    logger.info("Bhoomi RTC OCR Worker started (once=%s, poll_interval=%.1fs)", once, poll_interval)
    _worker_state["running"] = True
    _worker_state["started_at"] = datetime.now(timezone.utc).isoformat()
    _worker_state["last_error"] = None
    jobs_processed = 0
    startup_recovery_done = False

    try:
        while not _stop_event.is_set():
            db = SessionLocal()
            try:
                _worker_state["last_poll_at"] = datetime.now(timezone.utc).isoformat()

                if not startup_recovery_done:
                    recovery = recover_pending_and_stale_jobs(
                        db,
                        stale_after_seconds=600,
                        include_all_processing=recover_all_processing_on_start,
                    )
                    if any(recovery.values()):
                        logger.info("Worker startup recovery summary: %s", recovery)
                    startup_recovery_done = True

                job = fetch_next_job(db)
                if job:
                    _worker_state["current_job_id"] = str(job.id)
                    logger.info("Claimed processing job %s for document %s", job.id, job.document_id)
                    success = process_single_job(db, job)
                    _worker_state["current_job_id"] = None
                    if success:
                        _worker_state["jobs_processed"] += 1
                    else:
                        _worker_state["jobs_failed"] += 1
                    jobs_processed += 1
                else:
                    # Periodically sweep for orphaned OCR_PENDING docs or very stale PROCESSING jobs
                    recover_pending_and_stale_jobs(db, stale_after_seconds=600, include_all_processing=False)
                    if once:
                        break
                    _wait_or_stop(poll_interval)
            except KeyboardInterrupt:
                logger.info("Worker stopping on user interrupt...")
                break
            except Exception as e:
                _worker_state["current_job_id"] = None
                _worker_state["last_error"] = str(e)
                logger.exception("Worker loop exception: %s", e)
                if once:
                    break
                _wait_or_stop(poll_interval)
            finally:
                db.close()
    finally:
        _worker_state["running"] = False
        _worker_state["current_job_id"] = None
        logger.info("Bhoomi RTC OCR Worker stopped (jobs_processed=%s).", jobs_processed)

    return jobs_processed


def _spawn_worker_process(poll_interval: float) -> subprocess.Popen:
    """Launch backend.app.worker in a dedicated Python subprocess so OCR never blocks FastAPI HTTP handling."""
    env = os.environ.copy()
    env.setdefault("PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT", "False")
    env["PYTHONUNBUFFERED"] = "1"
    python_path = env.get("PYTHONPATH", "")
    if _PROJECT_ROOT not in python_path.split(os.pathsep):
        env["PYTHONPATH"] = f"{_PROJECT_ROOT}{os.pathsep}{python_path}" if python_path else _PROJECT_ROOT

    cmd = [
        sys.executable,
        "-u",
        "-m",
        "backend.app.worker",
        "--interval",
        str(poll_interval),
        "--recover-on-start",
    ]
    return subprocess.Popen(cmd, cwd=_PROJECT_ROOT, env=env)


def _supervise_worker_subprocess(poll_interval: float) -> None:
    """Keep the dedicated OCR worker subprocess alive and restart it automatically if it exits unexpectedly."""
    global _worker_proc
    while not _stop_event.wait(timeout=2.0):
        with _worker_lock:
            if _stop_event.is_set() or _worker_proc is None:
                break
            exit_code = _worker_proc.poll()
            if exit_code is not None:
                _worker_state["running"] = False
                _worker_state["last_error"] = f"OCR worker subprocess exited unexpectedly with code {exit_code}"
                logger.error(
                    "OCR worker subprocess exited unexpectedly (code=%s). Restarting...",
                    exit_code,
                )
                try:
                    _worker_proc = _spawn_worker_process(poll_interval)
                    _worker_state["running"] = True
                    _worker_state["pid"] = _worker_proc.pid
                    _worker_state["restarts"] += 1
                    _worker_state["started_at"] = datetime.now(timezone.utc).isoformat()
                    logger.info("Restarted OCR worker subprocess (pid=%s).", _worker_proc.pid)
                except Exception as exc:
                    _worker_state["last_error"] = str(exc)
                    logger.exception("Failed to restart OCR worker subprocess: %s", exc)


def start_background_worker(poll_interval: float = 1.5) -> Optional[subprocess.Popen]:
    """Start the managed OCR background worker subprocess (and lightweight watchdog) if not already running."""
    global _worker_proc, _supervisor_thread
    with _worker_lock:
        if _worker_proc is not None and _worker_proc.poll() is None:
            return _worker_proc
        configure_worker_logging()
        _stop_event.clear()
        _wakeup_event.clear()
        try:
            _worker_proc = _spawn_worker_process(poll_interval)
            _worker_state["mode"] = "subprocess"
            _worker_state["running"] = True
            _worker_state["pid"] = _worker_proc.pid
            _worker_state["started_at"] = datetime.now(timezone.utc).isoformat()
            _worker_state["last_error"] = None
            logger.info(
                "Managed OCR background worker subprocess started (pid=%s, interval=%.1fs).",
                _worker_proc.pid,
                poll_interval,
            )
        except Exception as exc:
            _worker_state["mode"] = "subprocess"
            _worker_state["running"] = False
            _worker_state["last_error"] = str(exc)
            logger.exception("Failed to start managed OCR background worker subprocess: %s", exc)
            raise

        if _supervisor_thread is None or not _supervisor_thread.is_alive():
            _supervisor_thread = threading.Thread(
                target=_supervise_worker_subprocess,
                kwargs={"poll_interval": poll_interval},
                name="bhoomi-ocr-watchdog",
                daemon=True,
            )
            _supervisor_thread.start()

        return _worker_proc


def stop_background_worker(timeout: float = 5.0) -> None:
    """Terminate the managed OCR worker subprocess and stop any in-process worker thread cleanly."""
    global _worker_proc, _worker_thread, _supervisor_thread
    with _worker_lock:
        _stop_event.set()
        _wakeup_event.set()
        if _worker_proc is not None:
            if _worker_proc.poll() is None:
                logger.info("Stopping OCR worker subprocess (pid=%s)...", _worker_proc.pid)
                _worker_proc.terminate()
                try:
                    _worker_proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    logger.warning("OCR worker subprocess did not terminate cleanly; killing.")
                    _worker_proc.kill()
                    _worker_proc.wait(timeout=2.0)
            _worker_proc = None
        if _worker_thread is not None and _worker_thread.is_alive():
            _worker_thread.join(timeout=timeout)
        _worker_thread = None
        _supervisor_thread = None
        _worker_state["running"] = False
        _worker_state["pid"] = None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Bhoomi RTC OCR & Extraction Background Worker")
    parser.add_argument("--once", action="store_true", help="Process available pending jobs and exit")
    parser.add_argument("--interval", type=float, default=1.5, help="Poll interval in seconds (default: 1.5)")
    parser.add_argument(
        "--recover-on-start",
        action="store_true",
        help="Recover interrupted PROCESSING jobs back to PENDING on startup",
    )
    args = parser.parse_args()

    run_worker(
        once=args.once,
        poll_interval=args.interval,
        recover_all_processing_on_start=args.recover_on_start,
    )
