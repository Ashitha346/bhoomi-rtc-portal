import os
import sys
import time
import argparse
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError

from backend.app.database import SessionLocal
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.processing_job import ProcessingJob, JobStatus
from backend.app.models.ocr_result import OCRResult
from backend.app.models.rtc_record import RTCRecord, RTCLandowner, RTCCrop
from backend.app.models.document_field import DocumentField
from backend.app.services.image_preprocessing import load_document_pages, preprocess_image
from backend.app.services.ocr_service import run_page_ocr
from backend.app.services.extraction_service import RTCExtractor
from backend.app.services.audit_service import log_audit

def process_single_job(db: Session, job: ProcessingJob) -> bool:
    """Process a single OCR and extraction job through the complete pipeline."""
    doc: Optional[Document] = db.query(Document).filter(Document.id == job.document_id).first()
    if not doc:
        job.status = JobStatus.FAILED
        job.error_message = f"Associated document {job.document_id} not found."
        db.commit()
        return False

    try:
        # 1. Update status to OCR_PROCESSING
        job.status = JobStatus.PROCESSING
        job.started_at = datetime.now(timezone.utc)
        job.attempts += 1
        doc.processing_status = ProcessingStatus.OCR_PROCESSING
        db.commit()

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
            },
        )

        # 2. Render and preprocess document pages
        raw_pages = load_document_pages(doc.storage_path)
        page_ocr_results: List[Dict[str, Any]] = []

        # Clear any prior OCR results if re-running
        db.query(OCRResult).filter(OCRResult.document_id == doc.id).delete()
        db.commit()

        for page_num, page_img in raw_pages:
            # OpenCV Preprocessing (readability, resize, denoise, contrast, deskew)
            preprocessed_img, metrics = preprocess_image(page_img)

            # PaddleOCR Execution (English + Kannada models with raw outputs)
            page_data = run_page_ocr(preprocessed_img, page_number=page_num)
            page_data["preprocessing_metrics"] = metrics
            page_ocr_results.append(page_data)

            # Store in ocr_results table
            ocr_record = OCRResult(
                document_id=doc.id,
                page_number=page_num,
                raw_text=page_data["raw_text"],
                bounding_boxes=page_data["bounding_boxes"],
                detected_language=page_data["detected_language"],
                overall_confidence=page_data["overall_confidence"],
                ocr_engine="PaddleOCR",
            )
            db.add(ocr_record)
        db.commit()

        # 3. Structured Field Extraction (6 field groups)
        extractor = RTCExtractor(page_ocr_results)
        extraction_res = extractor.extract_all()

        # Clear prior extracted fields and records if re-running
        db.query(DocumentField).filter(DocumentField.document_id == doc.id).delete()
        old_rtc = db.query(RTCRecord).filter(RTCRecord.document_id == doc.id).first()
        if old_rtc:
            db.delete(old_rtc)
        db.commit()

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
        db.flush()

        doc.processing_status = ProcessingStatus.PENDING_VERIFICATION
        doc.verification_status = VerificationStatus.PENDING_VERIFICATION
        job.status = JobStatus.COMPLETED
        job.completed_at = datetime.now(timezone.utc)
        db.commit()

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
        db.rollback()
        # Mark job as failed and store error details
        job.status = JobStatus.FAILED
        job.error_message = str(exc)
        doc.processing_status = ProcessingStatus.PROCESSING_FAILED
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

def run_worker(once: bool = False, poll_interval: float = 2.0) -> int:
    """Run the OCR and extraction background worker loop."""
    print(f"[*] Bhoomi RTC OCR Worker started (once={once}, poll_interval={poll_interval}s)")
    jobs_processed = 0

    while True:
        db = SessionLocal()
        try:
            job = fetch_next_job(db)
            if job:
                print(f"[+] Claimed processing job {job.id} for document {job.document_id}")
                success = process_single_job(db, job)
                print(f"[✓] Job {job.id} completed. Success: {success}")
                jobs_processed += 1
            else:
                if once:
                    break
                time.sleep(poll_interval)
        except KeyboardInterrupt:
            print("\n[*] Worker stopping on user interrupt...")
            break
        except Exception as e:
            print(f"[!] Worker exception: {e}")
            if once:
                break
            time.sleep(poll_interval)
        finally:
            db.close()

    return jobs_processed

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Bhoomi RTC OCR & Extraction Background Worker")
    parser.add_argument("--once", action="store_true", help="Process available pending jobs and exit")
    parser.add_argument("--interval", type=float, default=2.0, help="Poll interval in seconds (default: 2.0)")
    args = parser.parse_args()

    run_worker(once=args.once, poll_interval=args.interval)
