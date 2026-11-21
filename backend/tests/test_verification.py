import os
import pytest
from PIL import Image

from backend.app.models.employee import Employee
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.document_field import DocumentField
from backend.app.models.rtc_record import RTCRecord, RTCLandowner, RTCCrop
from backend.app.models.processing_job import ProcessingJob, JobStatus
from backend.app.models.verification_history import VerificationHistory
from backend.app.models.audit_log import AuditLog

def get_auth_header(client, employee_id="EMP_VR_TEST", password="TestPass456!"):
    resp = client.post(
        "/api/v1/auth/login",
        json={"employee_id": employee_id, "password": password},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}

def create_ready_document(db_session, tmp_path) -> Document:
    uploader = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    
    # Create dummy image file
    test_img = Image.new("RGB", (600, 400), color=(255, 255, 255))
    file_path = str(tmp_path / "rtc_verify_sample.jpg")
    test_img.save(file_path, "JPEG")

    doc = Document(
        document_type="RTC",
        original_filename="rtc_verify_sample.jpg",
        storage_path=file_path,
        file_hash="test_hash_12345",
        mime_type="image/jpeg",
        file_size=os.path.getsize(file_path),
        uploaded_by_id=uploader.id,
        processing_status=ProcessingStatus.PENDING_VERIFICATION,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )
    db_session.add(doc)
    db_session.flush()

    # Add 6 field groups
    fields_data = [
        ("survey_hissa", "45/2", "45/2", 0.95, 0.95, False),
        ("landowners", "Suresh Gowda", "Suresh Gowda", 0.88, 0.90, False),
        ("land_extent", "3-18", "3 Acres 18 Guntas", 0.92, 0.95, False),
        ("location", "Ramohalli", "Village: Ramohalli, Hobli: Kengeri, Taluk: South", 0.89, 0.90, False),
        ("mutation_number", "MR-45/2023", "MR-45/2023", 0.97, 0.95, False),
        ("crops", "Ragi 2-00", "Ragi (2 Acres 0 Guntas)", 0.35, 0.40, True),  # Low confidence < 40%
    ]

    for key, ext_val, norm_val, ocr_c, val_c, req_rev in fields_data:
        db_session.add(
            DocumentField(
                document_id=doc.id,
                field_key=key,
                extracted_value=ext_val,
                normalized_value=norm_val,
                ocr_confidence=ocr_c,
                validation_confidence=val_c,
                requires_human_review=req_rev,
                bbox=[[50, 50], [200, 50], [200, 100], [50, 100]],
                page_number=1,
            )
        )

    # Add RTC record & child tables
    rtc = RTCRecord(
        document_id=doc.id,
        survey_number="45",
        hissa_number="2",
        total_acres=3.0,
        total_guntas=18.0,
        village="Ramohalli",
        hobli="Kengeri",
        taluk="Bengaluru South",
        mutation_number="MR-45/2023",
    )
    db_session.add(rtc)
    db_session.flush()

    db_session.add(RTCLandowner(rtc_record_id=rtc.id, owner_name="Suresh Gowda", sequence_no=1))
    db_session.add(RTCCrop(rtc_record_id=rtc.id, crop_name="Ragi", cultivated_acres=2.0, cultivated_guntas=0.0))

    db_session.commit()
    db_session.refresh(doc)
    return doc

# --- Test 1: Verifier-Only Access Control ---
def test_verifier_only_access(client, db_session, tmp_path):
    doc = create_ready_document(db_session, tmp_path)
    headers_uploader = get_auth_header(client, "EMP_UP_TEST", "TestPass123!")

    # 1. Uploader attempting to access queue -> 403 Forbidden
    resp = client.get("/api/v1/verification/queue", headers=headers_uploader)
    assert resp.status_code == 403

    # 2. Uploader attempting to claim document -> 403 Forbidden
    resp = client.post(f"/api/v1/verification/documents/{doc.id}/claim", headers=headers_uploader)
    assert resp.status_code == 403

    # 3. Uploader attempting to submit verification -> 403 Forbidden
    resp = client.post(
        f"/api/v1/verification/documents/{doc.id}/submit",
        json={"fields": []},
        headers=headers_uploader,
    )
    assert resp.status_code == 403

    # 4. Unauthenticated access -> 401 Unauthorized
    resp = client.get("/api/v1/verification/queue")
    assert resp.status_code == 401

# --- Test 2: Verifier Queue and Claiming ---
def test_verifier_queue_and_claim(client, db_session, tmp_path):
    doc = create_ready_document(db_session, tmp_path)
    headers_vr1 = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")

    # 1. List queue
    resp = client.get("/api/v1/verification/queue", headers=headers_vr1)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 1
    queue_item = next(item for item in data["items"] if item["id"] == str(doc.id))
    assert queue_item["needs_review_count"] == 1  # Crops was < 40%
    assert queue_item["assigned_verifier_id"] is None

    # 2. Claim document
    claim_resp = client.post(f"/api/v1/verification/documents/{doc.id}/claim", headers=headers_vr1)
    assert claim_resp.status_code == 200
    assert claim_resp.json()["status"] == "CLAIMED"

    # Verify DB state
    db_session.refresh(doc)
    assert doc.processing_status == ProcessingStatus.UNDER_VERIFICATION
    assert doc.verification_status == VerificationStatus.UNDER_VERIFICATION
    assert doc.assigned_verifier.employee_id == "EMP_VR_TEST"

    # Audit log check
    audit = db_session.query(AuditLog).filter_by(action="DOCUMENT_CLAIMED", employee_code_attempted="EMP_VR_TEST").first()
    assert audit is not None
    assert audit.details.get("document_id") == str(doc.id)

# --- Test 3: Claim Conflict between Multiple Verifiers ---
def test_claim_conflict(client, db_session, tmp_path):
    doc = create_ready_document(db_session, tmp_path)
    headers_vr1 = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")
    headers_vr2 = get_auth_header(client, "EMP_VR_TEST2", "TestPass456!")

    # Verifier 1 claims the document
    resp1 = client.post(f"/api/v1/verification/documents/{doc.id}/claim", headers=headers_vr1)
    assert resp1.status_code == 200

    # Verifier 2 attempts to claim the same document -> 409 Conflict
    resp2 = client.post(f"/api/v1/verification/documents/{doc.id}/claim", headers=headers_vr2)
    assert resp2.status_code == 409
    err = resp2.json()["detail"]
    assert err["error_code"] == "DOCUMENT_ALREADY_CLAIMED"

    # Verifier 2 attempts to submit/edit Verifier 1's claimed document -> 403 Forbidden
    resp3 = client.post(
        f"/api/v1/verification/documents/{doc.id}/submit",
        json={"fields": [{"field_key": "survey_hissa", "is_confirmed": True}]},
        headers=headers_vr2,
    )
    assert resp3.status_code == 403

# --- Test 4: Save Draft and Reload ---
def test_save_draft_and_reload(client, db_session, tmp_path):
    doc = create_ready_document(db_session, tmp_path)
    headers_vr1 = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")

    # Verifier 1 claims
    client.post(f"/api/v1/verification/documents/{doc.id}/claim", headers=headers_vr1)

    # Save draft with corrected values
    draft_payload = {
        "fields": [
            {"field_key": "survey_hissa", "corrected_value": "45/2A", "is_confirmed": True},
            {"field_key": "landowners", "corrected_value": "Suresh H. Gowda", "is_confirmed": False},
        ],
        "landowners": [
            {"owner_name": "Suresh H. Gowda", "sequence_no": 1},
            {"owner_name": "Ramesh Gowda", "sequence_no": 2},
        ],
        "remarks": "Added second co-owner and corrected survey hissa suffix",
    }

    save_resp = client.post(
        f"/api/v1/verification/documents/{doc.id}/save-draft",
        json=draft_payload,
        headers=headers_vr1,
    )
    assert save_resp.status_code == 200
    assert save_resp.json()["status"] == "DRAFT_SAVED"

    # Document remains UNDER_VERIFICATION
    db_session.refresh(doc)
    assert doc.processing_status == ProcessingStatus.UNDER_VERIFICATION
    assert doc.verification_status == VerificationStatus.UNDER_VERIFICATION

    # Reload workspace to verify persistence of draft corrections
    ws_resp = client.get(f"/api/v1/verification/documents/{doc.id}", headers=headers_vr1)
    assert ws_resp.status_code == 200
    ws_data = ws_resp.json()

    survey_field = next(f for f in ws_data["fields"] if f["field_key"] == "survey_hissa")
    assert survey_field["corrected_value"] == "45/2A"
    assert survey_field["normalized_value"] == "45/2"  # Original normalized preserved

    assert len(ws_data["landowners"]) == 2

    # VerificationHistory check
    histories = db_session.query(VerificationHistory).filter_by(document_id=doc.id, action="SAVE_DRAFT").all()
    assert len(histories) >= 1

# --- Test 5: Blocked Submission when Fields Unconfirmed ---
def test_blocked_submission_unconfirmed_fields(client, db_session, tmp_path):
    doc = create_ready_document(db_session, tmp_path)
    headers_vr1 = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")
    client.post(f"/api/v1/verification/documents/{doc.id}/claim", headers=headers_vr1)

    # Submit with only 3 fields confirmed (missing 3)
    incomplete_payload = {
        "fields": [
            {"field_key": "survey_hissa", "corrected_value": "45/2", "is_confirmed": True},
            {"field_key": "landowners", "corrected_value": "Suresh Gowda", "is_confirmed": True},
            {"field_key": "land_extent", "corrected_value": "3 Acres 18 Guntas", "is_confirmed": True},
            {"field_key": "location", "corrected_value": "Ramohalli", "is_confirmed": False},
            {"field_key": "mutation_number", "corrected_value": "MR-45/2023", "is_confirmed": False},
            {"field_key": "crops", "corrected_value": "Ragi 2-00", "is_confirmed": False},
        ],
        "remarks": "Premature submission",
    }

    submit_resp = client.post(
        f"/api/v1/verification/documents/{doc.id}/submit",
        json=incomplete_payload,
        headers=headers_vr1,
    )
    # Must reject with 400
    assert submit_resp.status_code == 400
    err = submit_resp.json()["detail"]
    assert err["error_code"] == "UNREVIEWED_FIELDS_REMAINING"
    assert len(err["unreviewed_fields"]) == 3

    # Document must NEVER be marked verified automatically
    db_session.refresh(doc)
    assert doc.processing_status == ProcessingStatus.UNDER_VERIFICATION
    assert doc.verification_status == VerificationStatus.UNDER_VERIFICATION

# --- Test 6: Successful Full Verification Submission ---
def test_successful_verification_submission(client, db_session, tmp_path):
    doc = create_ready_document(db_session, tmp_path)
    headers_vr1 = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")
    client.post(f"/api/v1/verification/documents/{doc.id}/claim", headers=headers_vr1)

    # All 6 fields confirmed
    complete_payload = {
        "fields": [
            {"field_key": "survey_hissa", "corrected_value": "45/2", "is_confirmed": True},
            {"field_key": "landowners", "corrected_value": "Suresh Gowda", "is_confirmed": True},
            {"field_key": "land_extent", "corrected_value": "3 Acres 18 Guntas", "is_confirmed": True},
            {"field_key": "location", "corrected_value": "Ramohalli, Kengeri, Bengaluru", "is_confirmed": True},
            {"field_key": "mutation_number", "corrected_value": "MR-45/2023", "is_confirmed": True},
            {"field_key": "crops", "corrected_value": "Ragi (2 Acres)", "is_confirmed": True},
        ],
        "remarks": "All fields verified and certified accurate per official Pahani",
    }

    submit_resp = client.post(
        f"/api/v1/verification/documents/{doc.id}/submit",
        json=complete_payload,
        headers=headers_vr1,
    )
    assert submit_resp.status_code == 200
    assert submit_resp.json()["status"] == "VERIFIED"

    # Status updated to VERIFIED
    db_session.refresh(doc)
    assert doc.processing_status == ProcessingStatus.VERIFIED
    assert doc.verification_status == VerificationStatus.VERIFIED

    # Check verification history entries
    history_entries = db_session.query(VerificationHistory).filter_by(document_id=doc.id, action="VERIFY").all()
    assert len(history_entries) == 6

    # Check audit log
    audit = db_session.query(AuditLog).filter_by(action="VERIFICATION_COMPLETED", employee_code_attempted="EMP_VR_TEST").first()
    assert audit is not None
    assert audit.details.get("document_id") == str(doc.id)

# --- Test 7: Return Document for OCR Reprocessing ---
def test_return_for_reprocessing(client, db_session, tmp_path):
    doc = create_ready_document(db_session, tmp_path)
    headers_vr1 = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")
    client.post(f"/api/v1/verification/documents/{doc.id}/claim", headers=headers_vr1)

    # 1. Attempt return without remarks -> 422 Unprocessable Entity
    empty_remarks_resp = client.post(
        f"/api/v1/verification/documents/{doc.id}/return",
        json={"remarks": ""},
        headers=headers_vr1,
    )
    assert empty_remarks_resp.status_code == 422

    # 2. Return with mandatory remark
    return_resp = client.post(
        f"/api/v1/verification/documents/{doc.id}/return",
        json={"remarks": "OCR misread survey column due to scan skew. Please re-run."},
        headers=headers_vr1,
    )
    assert return_resp.status_code == 200
    assert return_resp.json()["status"] == "RETURNED_FOR_REPROCESSING"

    # Document status reset to OCR_PENDING and unassigned
    db_session.refresh(doc)
    assert doc.processing_status == ProcessingStatus.OCR_PENDING
    assert doc.verification_status == VerificationStatus.REPROCESS_REQUIRED
    assert doc.assigned_verifier_id is None

    # New ProcessingJob created
    new_job = db_session.query(ProcessingJob).filter_by(document_id=doc.id, status=JobStatus.PENDING).first()
    assert new_job is not None

    # Verification history & Audit log written
    hist = db_session.query(VerificationHistory).filter_by(document_id=doc.id, action="RETURN_REPROCESS").first()
    assert hist is not None
    assert "OCR misread" in hist.remarks

    audit = db_session.query(AuditLog).filter_by(action="RETURNED_FOR_REPROCESSING").first()
    assert audit is not None

# --- Test 8: Page Image Rendering Endpoint ---
def test_page_image_rendering(client, db_session, tmp_path):
    doc = create_ready_document(db_session, tmp_path)
    headers_vr1 = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")

    resp = client.get(
        f"/api/v1/verification/documents/{doc.id}/pages/1/image",
        headers=headers_vr1,
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("image/")
    assert len(resp.content) > 100
