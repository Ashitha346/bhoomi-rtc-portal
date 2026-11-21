import os
import io
from datetime import datetime, timedelta, timezone
import pytest
from PIL import Image

from backend.app.models.employee import Employee
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.processing_job import ProcessingJob, JobStatus
from backend.app.models.ocr_result import OCRResult
from backend.app.models.document_field import DocumentField
from backend.app.models.rtc_record import RTCRecord, RTCLandowner, RTCCrop
from backend.app.models.verification_history import VerificationHistory
from backend.app.models.audit_log import AuditLog
from backend.app.services.auth_service import create_access_token
from backend.app.worker import process_single_job
from backend.tests.test_ocr_worker import create_synthetic_rtc_image

def get_auth_headers(client, employee_id, password):
    resp = client.post(
        "/api/v1/auth/login",
        json={"employee_id": employee_id, "password": password},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}

# --- 1. Comprehensive End-to-End Lifecycle Test ---
def test_e2e_complete_lifecycle(client, db_session):
    # Step 1: Uploader login
    uploader_headers = get_auth_headers(client, "EMP_UP_TEST", "TestPass123!")

    # Step 2: Upload synthetic RTC document
    synthetic_bgr = create_synthetic_rtc_image()
    img_pil = Image.fromarray(synthetic_bgr)
    img_byte_arr = io.BytesIO()
    img_pil.save(img_byte_arr, format="PNG")
    png_bytes = img_byte_arr.getvalue()

    upload_resp = client.post(
        "/api/v1/documents/upload",
        files={"file": ("e2e_pahani.png", png_bytes, "image/png")},
        data={"document_type": "RTC"},
        headers=uploader_headers,
    )
    assert upload_resp.status_code == 201
    doc_id = upload_resp.json()["id"]
    assert upload_resp.json()["processing_status"] == "OCR_PENDING"

    # Verify job created in DB
    job = db_session.query(ProcessingJob).filter_by(document_id=doc_id).first()
    assert job is not None
    assert job.status == JobStatus.PENDING

    # Step 3: Background Worker execution
    worker_success = process_single_job(db_session, job)
    assert worker_success is True

    # Check document status after worker
    doc = db_session.query(Document).filter_by(id=doc_id).first()
    assert doc.processing_status == ProcessingStatus.PENDING_VERIFICATION
    assert doc.verification_status == VerificationStatus.PENDING_VERIFICATION

    # Check OCR results and DocumentFields stored
    ocr_res = db_session.query(OCRResult).filter_by(document_id=doc_id).first()
    assert ocr_res is not None
    assert ocr_res.overall_confidence > 0.5

    fields = db_session.query(DocumentField).filter_by(document_id=doc_id).all()
    assert len(fields) == 6

    # Step 4: Verifier Login and Queue Inspection
    verifier_headers = get_auth_headers(client, "EMP_VR_TEST", "TestPass456!")
    queue_resp = client.get("/api/v1/verification/queue", headers=verifier_headers)
    assert queue_resp.status_code == 200
    queue_ids = [q["id"] for q in queue_resp.json()["items"]]
    assert str(doc_id) in queue_ids

    # Step 5: Verifier claims the document
    claim_resp = client.post(f"/api/v1/verification/documents/{doc_id}/claim", headers=verifier_headers)
    assert claim_resp.status_code == 200
    db_session.refresh(doc)
    assert doc.processing_status == ProcessingStatus.UNDER_VERIFICATION
    assert doc.verification_status == VerificationStatus.UNDER_VERIFICATION

    # Step 6: Verifier saves a draft correction
    draft_payload = {
        "fields": [
            {"field_key": "survey_hissa", "corrected_value": "142/3A", "is_confirmed": True},
            {"field_key": "landowners", "corrected_value": "Suresh Gowda", "is_confirmed": False},
        ],
        "remarks": "Verified survey number and inspecting landowner spelling",
    }
    draft_resp = client.post(
        f"/api/v1/verification/documents/{doc_id}/save-draft",
        json=draft_payload,
        headers=verifier_headers,
    )
    assert draft_resp.status_code == 200

    # Step 7: Verifier submits final verification (All 6 fields confirmed)
    complete_payload = {
        "fields": [
            {"field_key": "survey_hissa", "corrected_value": "142/3A", "is_confirmed": True},
            {"field_key": "landowners", "corrected_value": "Suresh Gowda", "is_confirmed": True},
            {"field_key": "land_extent", "corrected_value": "3 Acres 18 Guntas", "is_confirmed": True},
            {"field_key": "location", "corrected_value": "Ramohalli, Kengeri, Bengaluru South", "is_confirmed": True},
            {"field_key": "mutation_number", "corrected_value": "MR-45/2023", "is_confirmed": True},
            {"field_key": "crops", "corrected_value": "Ragi 2-00", "is_confirmed": True},
        ],
        "landowners": [{"owner_name": "Suresh Gowda", "sequence_no": 1}],
        "crops": [{"crop_name": "Ragi", "cultivated_acres": 2.0, "cultivated_guntas": 0.0}],
        "remarks": "Final legal certification complete",
    }
    submit_resp = client.post(
        f"/api/v1/verification/documents/{doc_id}/submit",
        json=complete_payload,
        headers=verifier_headers,
    )
    assert submit_resp.status_code == 200
    assert submit_resp.json()["status"] == "VERIFIED"

    # Step 8: Verify persistence of VERIFIED record and Audit Logs
    db_session.refresh(doc)
    assert doc.processing_status == ProcessingStatus.VERIFIED
    assert doc.verification_status == VerificationStatus.VERIFIED

    # Check child tables
    rtc = db_session.query(RTCRecord).filter_by(document_id=doc_id).first()
    assert rtc is not None
    assert rtc.survey_number == "142"
    assert len(rtc.owners) == 1
    assert rtc.owners[0].owner_name == "Suresh Gowda"

    # Check verification history
    history = db_session.query(VerificationHistory).filter_by(document_id=doc_id, action="VERIFY").all()
    assert len(history) == 6

    # Check complete audit trail
    actions = [a.action for a in db_session.query(AuditLog).filter_by(employee_code_attempted="EMP_UP_TEST").all()]
    assert "DOCUMENT_UPLOADED" in actions
    assert "OCR_STARTED" in actions
    assert "OCR_COMPLETED" in actions

    vr_actions = [a.action for a in db_session.query(AuditLog).filter_by(employee_code_attempted="EMP_VR_TEST").all()]
    assert "DOCUMENT_CLAIMED" in actions or "DOCUMENT_CLAIMED" in vr_actions
    assert "VERIFICATION_COMPLETED" in actions or "VERIFICATION_COMPLETED" in vr_actions

# --- 2. Security Check: Path Traversal Prevention on Upload ---
def test_security_path_traversal(client):
    headers = get_auth_headers(client, "EMP_UP_TEST", "TestPass123!")
    img = Image.new("RGB", (300, 300), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    # Path traversal attack filename with valid image extension
    attack_filename = "../../../../windows/exploit.png"
    resp = client.post(
        "/api/v1/documents/upload",
        files={"file": (attack_filename, buf.getvalue(), "image/png")},
        data={"document_type": "RTC"},
        headers=headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    # Stored original filename must be sanitized basename, not path traversal
    assert ".." not in data["original_filename"]
    assert "exploit.png" in data["original_filename"]

    # Traversal with invalid extension rejected with 400
    bad_ext_resp = client.post(
        "/api/v1/documents/upload",
        files={"file": ("../../../../etc/passwd", b"root:x:0:0:", "text/plain")},
        data={"document_type": "RTC"},
        headers=headers,
    )
    assert bad_ext_resp.status_code == 400

# --- 3. Security Check: SQL Injection Prevention on Filters ---
def test_security_sql_injection_on_filters(client):
    headers_vr = get_auth_headers(client, "EMP_VR_TEST", "TestPass456!")

    # Injection attempts
    sqli_status = "' OR '1'='1"
    sqli_uploader = "admin'; DROP TABLE documents; --"
    sqli_doc_id = "1' UNION SELECT * FROM employees --"

    resp = client.get(
        f"/api/v1/analytics/verifier/history?status={sqli_status}&uploader_code={sqli_uploader}&document_id={sqli_doc_id}",
        headers=headers_vr,
    )
    assert resp.status_code == 200
    # Safe query execution: returns 0 matches without executing SQL injection
    assert resp.json()["total"] == 0

# --- 4. Security Check: Expired Token Rejection ---
def test_security_expired_token(client):
    # Create expired token (-10 minutes)
    expired_token = create_access_token(
        data={"sub": "EMP_UP_TEST", "role": "UPLOADER", "id": "dummy_id"},
        expires_delta=timedelta(minutes=-10),
    )
    resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert resp.status_code == 401
    assert "Token has expired" in resp.json()["detail"]

# --- 5. Security Check: Unauthenticated File Access ---
def test_security_unauthenticated_file_access(client):
    resp = client.get("/api/v1/documents/00000000-0000-0000-0000-000000000000/file")
    assert resp.status_code == 401

# --- 6. Security Check: Cross-Role Endpoint Access Denial ---
def test_security_cross_role_access(client):
    headers_up = get_auth_headers(client, "EMP_UP_TEST", "TestPass123!")
    headers_vr = get_auth_headers(client, "EMP_VR_TEST", "TestPass456!")

    # Uploader hitting verifier queue
    assert client.get("/api/v1/verification/queue", headers=headers_up).status_code == 403

    # Verifier hitting uploader upload
    img = Image.new("RGB", (200, 200))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    assert client.post(
        "/api/v1/documents/upload",
        files={"file": ("test.jpg", buf.getvalue(), "image/jpeg")},
        data={"document_type": "RTC"},
        headers=headers_vr,
    ).status_code == 403

# --- 7. Failure Check: OCR Processing Error sets PROCESSING_FAILED ---
def test_failure_ocr_sets_processing_failed(client, db_session):
    u = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()

    # Document pointing to corrupted non-image file
    doc = Document(
        document_type="RTC",
        original_filename="broken.png",
        storage_path="/tmp/corrupted_scan.png",
        file_hash="corrupt_hash",
        mime_type="image/png",
        file_size=50,
        uploaded_by_id=u.id,
        processing_status=ProcessingStatus.OCR_PENDING,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )
    db_session.add(doc)
    db_session.flush()

    job = ProcessingJob(document_id=doc.id, status=JobStatus.PENDING)
    db_session.add(job)
    db_session.commit()

    # Worker executes and handles failure
    success = process_single_job(db_session, job)
    assert success is False

    db_session.refresh(doc)
    db_session.refresh(job)
    assert doc.processing_status == ProcessingStatus.PROCESSING_FAILED
    assert job.status == JobStatus.FAILED
    assert len(job.error_message) > 5

    # Audit log check
    audit = db_session.query(AuditLog).filter_by(action="OCR_FAILED", employee_code_attempted="EMP_UP_TEST").first()
    assert audit is not None
    assert audit.details.get("error") is not None

# --- 8. Persistence Check: Data survives session closure & reload ---
def test_persistence_across_session_reload(db_session, tmp_path):
    u = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    test_img = tmp_path / "persist_rtc.png"
    Image.new("RGB", (200, 200)).save(str(test_img))

    doc = Document(
        document_type="RTC",
        original_filename="persist_rtc.png",
        storage_path=str(test_img),
        file_hash="persist_hash_123",
        mime_type="image/png",
        file_size=100,
        uploaded_by_id=u.id,
        processing_status=ProcessingStatus.VERIFIED,
        verification_status=VerificationStatus.VERIFIED,
    )
    db_session.add(doc)
    db_session.flush()

    rtc = RTCRecord(document_id=doc.id, survey_number="77", hissa_number="1B")
    db_session.add(rtc)
    db_session.flush()
    db_session.add(RTCLandowner(rtc_record_id=rtc.id, owner_name="Shivanna", sequence_no=1))
    db_session.commit()
    doc_id = doc.id

    # Simulate connection/session reload
    db_session.expunge_all()

    reloaded_doc = db_session.query(Document).filter_by(id=doc_id).first()
    assert reloaded_doc is not None
    assert reloaded_doc.processing_status == ProcessingStatus.VERIFIED
    assert os.path.exists(reloaded_doc.storage_path)

    reloaded_rtc = db_session.query(RTCRecord).filter_by(document_id=doc_id).first()
    assert reloaded_rtc is not None
    assert reloaded_rtc.survey_number == "77"
    assert reloaded_rtc.owners[0].owner_name == "Shivanna"
