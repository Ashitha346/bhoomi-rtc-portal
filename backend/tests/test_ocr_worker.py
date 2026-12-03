import os
import io
import pytest
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend.app.models.employee import Employee, EmployeeRole
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.processing_job import ProcessingJob, JobStatus
from backend.app.models.ocr_result import OCRResult
from backend.app.models.document_field import DocumentField
from backend.app.models.rtc_record import RTCRecord, RTCLandowner, RTCCrop
from backend.app.models.audit_log import AuditLog
from backend.app.services.image_preprocessing import preprocess_image, check_readability, deskew_image
from backend.app.services.ocr_service import run_page_ocr
from backend.app.services.extraction_service import RTCExtractor
from backend.app.worker import (
    process_single_job,
    recover_pending_and_stale_jobs,
    retry_failed_job,
)

def create_synthetic_rtc_image(width=1200, height=800) -> np.ndarray:
    """Generate a clearly labeled synthetic RTC image with English and Kannada fields."""
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)

    font_path = "C:/Windows/Fonts/Nirmala.ttc"
    font = ImageFont.truetype(font_path, 24) if os.path.exists(font_path) else ImageFont.load_default()

    # Title
    draw.text((40, 30), "FORM NO. 16 - RECORD OF RIGHTS (RTC / PAHAANI)", fill=(0, 0, 0), font=font)
    draw.text((40, 65), "ಕರ್ನಾಟಕ ಸರ್ಕಾರ - ಭೂಮಿ ಭೂ ದಾಖಲೆಗಳು", fill=(0, 0, 0), font=font)

    # 1. Survey / Hissa
    draw.text((40, 120), "Survey No / Sy No: 142/3A", fill=(0, 0, 0), font=font)
    draw.text((400, 120), "ಸರ್ವೆ ಸಂಖ್ಯೆ: 142/3A", fill=(0, 0, 0), font=font)

    # 2. Landowner Name
    draw.text((40, 180), "Owner Name: Suresh Gowda", fill=(0, 0, 0), font=font)
    draw.text((400, 180), "ಮಾಲೀಕರ ಹೆಸರು: ಸುರೇಶ್ ಗೌಡ", fill=(0, 0, 0), font=font)

    # 3. Total Extent
    draw.text((40, 240), "Total Extent: 3-18 (3 Acres 18 Guntas)", fill=(0, 0, 0), font=font)
    draw.text((400, 240), "ಒಟ್ಟು ವಿಸ್ತೀರ್ಣ: 3-18 (3 ಎಕರೆ 18 ಗುಂಟೆ)", fill=(0, 0, 0), font=font)

    # 4. Location
    draw.text((40, 300), "Village: Ramohalli  Hobli: Kengeri  Taluk: Bengaluru South", fill=(0, 0, 0), font=font)

    # 5. Mutation Number
    draw.text((40, 360), "Mutation No: MR-45/2023", fill=(0, 0, 0), font=font)

    # 6. Crops
    draw.text((40, 420), "Crop Name: Ragi 2-00", fill=(0, 0, 0), font=font)

    return np.array(img)

# --- Test 1: OpenCV Image Preprocessing ---
def test_opencv_preprocessing():
    synthetic_bgr = create_synthetic_rtc_image()
    preprocessed, metrics = preprocess_image(synthetic_bgr)

    assert preprocessed is not None
    assert isinstance(metrics, dict)
    assert "sharpness_score" in metrics
    assert "mean_brightness" in metrics
    assert "contrast_score" in metrics
    assert "is_readable" in metrics
    assert metrics["is_readable"] is True

    # Test deskew
    straight_img, angle = deskew_image(synthetic_bgr)
    assert straight_img is not None
    assert abs(angle) < 5.0

# --- Test 2: PaddleOCR Engine Execution & Raw Results ---
def test_paddleocr_engine_execution():
    synthetic_bgr = create_synthetic_rtc_image()
    preprocessed, _ = preprocess_image(synthetic_bgr)

    ocr_data = run_page_ocr(preprocessed, page_number=1)

    assert ocr_data["page_number"] == 1
    assert len(ocr_data["raw_text"]) > 0
    assert ocr_data["overall_confidence"] > 0.0
    assert "raw_en" in ocr_data
    assert "raw_ka" in ocr_data
    assert "bounding_boxes" in ocr_data
    assert len(ocr_data["bounding_boxes"]) >= 5

# --- Test 3: Structured Field Extraction Rules & Separate Confidences ---
def test_field_extraction_rules():
    synthetic_bgr = create_synthetic_rtc_image()
    ocr_data = run_page_ocr(synthetic_bgr, page_number=1)

    extractor = RTCExtractor([ocr_data])
    fields = extractor.extract_all()

    # 1. Survey / Hissa
    surv = fields["survey_hissa"]
    assert surv["survey_number"] == "142"
    assert surv["hissa_number"] == "3A"
    assert surv["normalized_value"] == "142/3A"
    assert surv["ocr_confidence"] > 0.5
    assert surv["validation_confidence"] > 0.5
    assert surv["bbox"] is not None

    # 2. Landowner Name
    owner = fields["landowners"]
    assert "Suresh Gowda" in owner["normalized_value"]
    assert owner["ocr_confidence"] > 0.5
    assert len(owner["owners_list"]) >= 1

    # 3. Total Extent
    extent = fields["land_extent"]
    assert extent["acres"] == 3.0
    assert extent["guntas"] == 18.0
    assert "3 Acres 18 Guntas" in extent["normalized_value"]
    assert extent["ocr_confidence"] > 0.5

    # 4. Location
    loc = fields["location"]
    assert loc["village"] is not None
    assert loc["ocr_confidence"] > 0.5

    # 5. Mutation Number
    mut = fields["mutation_number"]
    assert mut["mutation_number"] is not None
    assert "MR" in mut["mutation_number"]

    # 6. Crops
    crops = fields["crops"]
    assert crops["normalized_value"] is not None
    assert len(crops["crops_list"]) >= 1

    # Test Missing Field Confidence Formula: missing fields must be null with confidence 0.0
    empty_extractor = RTCExtractor([{"page_number": 1, "bounding_boxes": []}])
    empty_fields = empty_extractor.extract_all()
    for key, f in empty_fields.items():
        assert f["ocr_confidence"] == 0.0
        assert f["validation_confidence"] == 0.0
        assert f["requires_human_review"] is True

# --- Test 4: End-to-End Background Worker Processing ---
def test_worker_end_to_end_job_processing(db_session, tmp_path):
    # Create test image file on disk
    synthetic_bgr = create_synthetic_rtc_image()
    test_file_path = str(tmp_path / "test_rtc_scan.png")
    Image.fromarray(synthetic_bgr).save(test_file_path)

    uploader = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()

    # 1. Create document in OCR_PENDING status
    doc = Document(
        document_type="RTC",
        original_filename="test_rtc_scan.png",
        storage_path=test_file_path,
        file_hash="dummy_hash_for_test",
        mime_type="image/png",
        file_size=os.path.getsize(test_file_path),
        uploaded_by_id=uploader.id,
        processing_status=ProcessingStatus.OCR_PENDING,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )
    db_session.add(doc)
    db_session.flush()

    # 2. Create pending job
    job = ProcessingJob(
        document_id=doc.id,
        status=JobStatus.PENDING,
    )
    db_session.add(job)
    db_session.commit()

    # 3. Execute worker processing on this job
    success = process_single_job(db_session, job)
    assert success is True

    # 4. Verify Document and Job status progression
    db_session.refresh(doc)
    db_session.refresh(job)
    assert doc.processing_status == ProcessingStatus.PENDING_VERIFICATION
    assert job.status == JobStatus.COMPLETED
    assert job.completed_at is not None

    # 5. Verify ocr_results stored
    ocr_rows = db_session.query(OCRResult).filter_by(document_id=doc.id).all()
    assert len(ocr_rows) == 1
    assert ocr_rows[0].overall_confidence > 0.0
    assert len(ocr_rows[0].raw_text) > 20

    # 6. Verify document_fields stored
    fields = db_session.query(DocumentField).filter_by(document_id=doc.id).all()
    assert len(fields) == 6
    field_keys = {f.field_key for f in fields}
    assert field_keys == {"survey_hissa", "landowners", "land_extent", "location", "mutation_number", "crops"}

    # 7. Verify rtc_records and child tables
    rtc = db_session.query(RTCRecord).filter_by(document_id=doc.id).first()
    assert rtc is not None
    assert rtc.survey_number == "142"
    assert rtc.hissa_number == "3A"
    assert float(rtc.total_acres) == 3.0

    # Landowners child table
    owners = db_session.query(RTCLandowner).filter_by(rtc_record_id=rtc.id).all()
    assert len(owners) >= 1
    assert "Suresh Gowda" in owners[0].owner_name

    # Crops child table
    crops = db_session.query(RTCCrop).filter_by(rtc_record_id=rtc.id).all()
    assert len(crops) >= 1

    # 8. Verify Audit Logs (OCR_STARTED, OCR_COMPLETED)
    started_log = db_session.query(AuditLog).filter_by(action="OCR_STARTED", employee_code_attempted="EMP_UP_TEST").first()
    assert started_log is not None
    assert started_log.details.get("document_id") == doc.id

    completed_log = db_session.query(AuditLog).filter_by(action="OCR_COMPLETED", employee_code_attempted="EMP_UP_TEST").first()
    assert completed_log is not None
    assert completed_log.details.get("document_id") == doc.id

# --- Test 5: Worker Failure Handling ---
def test_worker_failure_handling(db_session):
    uploader = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()

    # Document pointing to nonexistent file
    doc = Document(
        document_type="RTC",
        original_filename="nonexistent_file.png",
        storage_path="C:/nonexistent/path/to/missing.png",
        file_hash="dummy_hash_for_missing",
        mime_type="image/png",
        file_size=1000,
        uploaded_by_id=uploader.id,
        processing_status=ProcessingStatus.OCR_PENDING,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )
    db_session.add(doc)
    db_session.flush()

    job = ProcessingJob(
        document_id=doc.id,
        status=JobStatus.PENDING,
    )
    db_session.add(job)
    db_session.commit()

    success = process_single_job(db_session, job)
    assert success is False

    db_session.refresh(doc)
    db_session.refresh(job)
    assert doc.processing_status == ProcessingStatus.PROCESSING_FAILED
    assert job.status == JobStatus.FAILED
    assert job.error_message is not None

    # Check failure audit log
    failure_log = db_session.query(AuditLog).filter_by(action="OCR_FAILED", employee_code_attempted="EMP_UP_TEST").first()
    assert failure_log is not None
    assert failure_log.details.get("document_id") == doc.id


# --- Test 6: Recovery of Orphaned Pending Docs, Stale Jobs, Duplicate Prevention & Safe Retries ---
def test_worker_recovery_duplicate_guard_and_retry(db_session, tmp_path):
    uploader = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    synthetic_bgr = create_synthetic_rtc_image()
    img_path = str(tmp_path / "recoverable_rtc.png")
    Image.fromarray(synthetic_bgr).save(img_path)

    # 1. Orphan OCR_PENDING document without any ProcessingJob
    orphan_doc = Document(
        document_type="RTC",
        original_filename="orphan_rtc.png",
        storage_path=img_path,
        file_hash="hash_orphan",
        mime_type="image/png",
        file_size=os.path.getsize(img_path),
        uploaded_by_id=uploader.id,
        processing_status=ProcessingStatus.OCR_PENDING,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )
    db_session.add(orphan_doc)

    # 2. Stale OCR_PROCESSING job from interrupted worker (attempts < max_attempts)
    stale_doc = Document(
        document_type="RTC",
        original_filename="stale_rtc.png",
        storage_path=img_path,
        file_hash="hash_stale",
        mime_type="image/png",
        file_size=os.path.getsize(img_path),
        uploaded_by_id=uploader.id,
        processing_status=ProcessingStatus.OCR_PROCESSING,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )
    db_session.add(stale_doc)
    db_session.flush()

    stale_job = ProcessingJob(
        document_id=stale_doc.id,
        status=JobStatus.PROCESSING,
        attempts=1,
        max_attempts=3,
    )
    db_session.add(stale_job)
    db_session.commit()

    summary = recover_pending_and_stale_jobs(db_session, include_all_processing=True)
    assert summary["queued_orphans"] == 1
    assert summary["recovered_stale"] == 1

    db_session.refresh(stale_doc)
    db_session.refresh(stale_job)
    assert stale_doc.processing_status == ProcessingStatus.OCR_PENDING
    assert stale_job.status == JobStatus.PENDING

    orphan_jobs = db_session.query(ProcessingJob).filter_by(document_id=orphan_doc.id).all()
    assert len(orphan_jobs) == 1
    assert orphan_jobs[0].status == JobStatus.PENDING

    # 3. Duplicate active job guard
    dup_job = ProcessingJob(document_id=stale_doc.id, status=JobStatus.PENDING)
    db_session.add(dup_job)
    stale_job.status = JobStatus.PROCESSING
    db_session.commit()
    assert process_single_job(db_session, dup_job) is False

    # 4. Safe retry after failure
    stale_job.status = JobStatus.FAILED
    stale_job.error_message = "Simulated transient error"
    stale_doc.processing_status = ProcessingStatus.PROCESSING_FAILED
    db_session.commit()

    retried = retry_failed_job(db_session, stale_doc.id)
    assert retried is not None
    assert retried.status == JobStatus.PENDING
    db_session.refresh(stale_doc)
    assert stale_doc.processing_status == ProcessingStatus.OCR_PENDING

    assert process_single_job(db_session, retried) is True
    db_session.refresh(stale_doc)
    assert stale_doc.processing_status == ProcessingStatus.PENDING_VERIFICATION
