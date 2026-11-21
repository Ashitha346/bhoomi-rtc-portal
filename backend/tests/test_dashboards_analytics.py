from datetime import datetime, timedelta, timezone, date
import pytest
from backend.app.models.employee import Employee
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.document_field import DocumentField

def get_auth_header(client, employee_id="EMP_UP_TEST", password="TestPass123!"):
    resp = client.post(
        "/api/v1/auth/login",
        json={"employee_id": employee_id, "password": password},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}

# --- Test 1: Uploader Dashboard - Own Documents Only & Accurate SQL Counts ---
def test_uploader_dashboard_metrics_and_isolation(client, db_session):
    u1 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    u2 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST2").first()

    headers_u1 = get_auth_header(client, "EMP_UP_TEST", "TestPass123!")
    headers_u2 = get_auth_header(client, "EMP_UP_TEST2", "TestPass123!")

    now = datetime.now(timezone.utc)

    # 1. Check empty state
    empty_resp = client.get("/api/v1/analytics/uploader", headers=headers_u1)
    assert empty_resp.status_code == 200
    assert empty_resp.json()["total_uploaded"] == 0

    # 2. Populate Uploader 1 documents
    d1 = Document(
        document_type="RTC",
        original_filename="doc1_today.png",
        storage_path="/tmp/doc1.png",
        file_hash="hash1",
        mime_type="image/png",
        file_size=1000,
        uploaded_by_id=u1.id,
        uploaded_at=now,
        processing_status=ProcessingStatus.OCR_PENDING,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )
    d2 = Document(
        document_type="RTC",
        original_filename="doc2_today.png",
        storage_path="/tmp/doc2.png",
        file_hash="hash2",
        mime_type="image/png",
        file_size=1200,
        uploaded_by_id=u1.id,
        uploaded_at=now,
        processing_status=ProcessingStatus.OCR_PROCESSING,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )
    d3 = Document(
        document_type="RTC",
        original_filename="doc3_verified.png",
        storage_path="/tmp/doc3.png",
        file_hash="hash3",
        mime_type="image/png",
        file_size=1500,
        uploaded_by_id=u1.id,
        uploaded_at=now - timedelta(days=2),
        processing_status=ProcessingStatus.VERIFIED,
        verification_status=VerificationStatus.VERIFIED,
    )
    d4 = Document(
        document_type="RTC",
        original_filename="doc4_failed.png",
        storage_path="/tmp/doc4.png",
        file_hash="hash4",
        mime_type="image/png",
        file_size=800,
        uploaded_by_id=u1.id,
        uploaded_at=now - timedelta(days=4),
        processing_status=ProcessingStatus.PROCESSING_FAILED,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )

    # Populate Uploader 2 document (should NOT be visible to Uploader 1)
    d_u2 = Document(
        document_type="RTC",
        original_filename="u2_private.png",
        storage_path="/tmp/u2.png",
        file_hash="hash_u2",
        mime_type="image/png",
        file_size=2000,
        uploaded_by_id=u2.id,
        uploaded_at=now,
        processing_status=ProcessingStatus.OCR_PENDING,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )

    db_session.add_all([d1, d2, d3, d4, d_u2])
    db_session.commit()

    # Query Uploader 1 analytics
    resp1 = client.get("/api/v1/analytics/uploader", headers=headers_u1)
    assert resp1.status_code == 200
    data1 = resp1.json()

    assert data1["total_uploaded"] == 4  # Does not include Uploader 2's document
    assert data1["uploaded_today"] == 2
    assert data1["uploaded_this_week"] >= 3
    assert data1["pending_ocr"] == 1
    assert data1["currently_processing"] == 1
    assert data1["successfully_processed"] == 1
    assert data1["failed_uploads"] == 1

    # Query Uploader 1 history table (/api/v1/documents)
    history_resp = client.get("/api/v1/documents?page=1&page_size=10", headers=headers_u1)
    assert history_resp.status_code == 200
    history_data = history_resp.json()
    assert history_data["total"] == 4
    filenames = [item["original_filename"] for item in history_data["items"]]
    assert "u2_private.png" not in filenames

    # Verify Uploader 2 only sees 1 document
    resp2 = client.get("/api/v1/analytics/uploader", headers=headers_u2)
    assert resp2.status_code == 200
    assert resp2.json()["total_uploaded"] == 1

# --- Test 2: Verifier Dashboard - Real SQL Analytics Metrics ---
def test_verifier_dashboard_analytics(client, db_session):
    u1 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    v1 = db_session.query(Employee).filter_by(employee_id="EMP_VR_TEST").first()

    headers_vr = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")
    now = datetime.now(timezone.utc)

    # Document 1: Pending verification, unassigned
    doc1 = Document(
        document_type="RTC",
        original_filename="pending_unassigned.jpg",
        storage_path="/tmp/p1.jpg",
        file_hash="h1",
        mime_type="image/jpeg",
        file_size=1000,
        uploaded_by_id=u1.id,
        processing_status=ProcessingStatus.PENDING_VERIFICATION,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )

    # Document 2: Under verification, assigned to v1, requires correction (< 40% confidence)
    doc2 = Document(
        document_type="RTC",
        original_filename="under_review_needs_corr.jpg",
        storage_path="/tmp/p2.jpg",
        file_hash="h2",
        mime_type="image/jpeg",
        file_size=1100,
        uploaded_by_id=u1.id,
        assigned_verifier_id=v1.id,
        claimed_at=now - timedelta(minutes=5),
        processing_status=ProcessingStatus.UNDER_VERIFICATION,
        verification_status=VerificationStatus.UNDER_VERIFICATION,
    )

    # Document 3: Verified today by v1, claimed 2 minutes before completion (120s duration)
    claim_time3 = now - timedelta(minutes=10)
    verify_time3 = claim_time3 + timedelta(seconds=120)
    doc3 = Document(
        document_type="RTC",
        original_filename="verified_doc1.jpg",
        storage_path="/tmp/p3.jpg",
        file_hash="h3",
        mime_type="image/jpeg",
        file_size=1200,
        uploaded_by_id=u1.id,
        assigned_verifier_id=v1.id,
        claimed_at=claim_time3,
        updated_at=verify_time3,
        processing_status=ProcessingStatus.VERIFIED,
        verification_status=VerificationStatus.VERIFIED,
    )

    # Document 4: Verified today by v1, claimed 1 minute before completion (60s duration)
    claim_time4 = now - timedelta(minutes=5)
    verify_time4 = claim_time4 + timedelta(seconds=60)
    doc4 = Document(
        document_type="RTC",
        original_filename="verified_doc2.jpg",
        storage_path="/tmp/p4.jpg",
        file_hash="h4",
        mime_type="image/jpeg",
        file_size=1300,
        uploaded_by_id=u1.id,
        assigned_verifier_id=v1.id,
        claimed_at=claim_time4,
        updated_at=verify_time4,
        processing_status=ProcessingStatus.VERIFIED,
        verification_status=VerificationStatus.VERIFIED,
    )

    db_session.add_all([doc1, doc2, doc3, doc4])
    db_session.flush()

    # Add low-confidence field to doc2 (< 40%)
    field_low = DocumentField(
        document_id=doc2.id,
        field_key="crops",
        extracted_value="Low Conf",
        ocr_confidence=0.32,  # < 40% triggers requires_human_review
        requires_human_review=True,
    )
    db_session.add(field_low)
    db_session.commit()

    # Fetch verifier analytics
    resp = client.get("/api/v1/analytics/verifier", headers=headers_vr)
    assert resp.status_code == 200
    data = resp.json()

    assert data["total_assigned"] == 3  # doc2, doc3, doc4
    assert data["pending_verification"] == 2  # doc1 (PENDING) + doc2 (UNDER_VERIFICATION)
    assert data["verified_documents"] == 2  # doc3 + doc4
    assert data["documents_requiring_correction"] == 1  # doc2 has field < 40%
    assert data["processed_today"] == 2  # doc3 + doc4 verified today

    # Average time: (120 + 60) / 2 = 90.0 seconds
    assert data["average_verification_time_seconds"] == 90.0
    assert data["average_verification_time_formatted"] == "1m 30s"

# --- Test 3: Verifier Analytics - Insufficient Data for Average Time ---
def test_verifier_avg_time_empty(client, db_session):
    headers_vr = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")

    # Clean DB: No verified documents exist
    resp = client.get("/api/v1/analytics/verifier", headers=headers_vr)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_assigned"] == 0
    assert data["verified_documents"] == 0
    assert data["average_verification_time_seconds"] is None
    assert data["average_verification_time_formatted"] is None

# --- Test 4: Verifier History Table Filters ---
def test_verifier_history_filters(client, db_session):
    u1 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    u2 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST2").first()
    v1 = db_session.query(Employee).filter_by(employee_id="EMP_VR_TEST").first()
    headers_vr = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")

    now = datetime.now(timezone.utc)

    d1 = Document(
        document_type="RTC",
        original_filename="search_survey_pahani.jpg",
        storage_path="/tmp/f1.jpg",
        file_hash="f1",
        mime_type="image/jpeg",
        file_size=1000,
        uploaded_by_id=u1.id,
        uploaded_at=now - timedelta(days=1),
        assigned_verifier_id=v1.id,
        processing_status=ProcessingStatus.VERIFIED,
        verification_status=VerificationStatus.VERIFIED,
    )
    d2 = Document(
        document_type="RTC",
        original_filename="pending_review_pahani.jpg",
        storage_path="/tmp/f2.jpg",
        file_hash="f2",
        mime_type="image/jpeg",
        file_size=1100,
        uploaded_by_id=u2.id,
        uploaded_at=now,
        processing_status=ProcessingStatus.PENDING_VERIFICATION,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )
    db_session.add_all([d1, d2])
    db_session.commit()

    # 1. No filter -> Returns both
    resp = client.get("/api/v1/analytics/verifier/history", headers=headers_vr)
    assert resp.status_code == 200
    assert resp.json()["total"] == 2

    # 2. Filter by status: VERIFIED
    resp_stat = client.get("/api/v1/analytics/verifier/history?status=VERIFIED", headers=headers_vr)
    assert resp_stat.status_code == 200
    assert resp_stat.json()["total"] == 1
    assert resp_stat.json()["items"][0]["original_filename"] == "search_survey_pahani.jpg"

    # 3. Filter by uploader: EMP_UP_TEST2
    resp_up = client.get("/api/v1/analytics/verifier/history?uploader_code=EMP_UP_TEST2", headers=headers_vr)
    assert resp_up.status_code == 200
    assert resp_up.json()["total"] == 1
    assert resp_up.json()["items"][0]["original_filename"] == "pending_review_pahani.jpg"

    # 4. Filter by document_id prefix
    doc_id_prefix = str(d1.id)[:8]
    resp_id = client.get(f"/api/v1/analytics/verifier/history?document_id={doc_id_prefix}", headers=headers_vr)
    assert resp_id.status_code == 200
    assert resp_id.json()["total"] == 1
    assert resp_id.json()["items"][0]["document_id"] == str(d1.id)

    # 5. Filter with non-matching status -> empty state
    resp_empty = client.get("/api/v1/analytics/verifier/history?status=PROCESSING_FAILED", headers=headers_vr)
    assert resp_empty.status_code == 200
    assert resp_empty.json()["total"] == 0
    assert resp_empty.json()["items"] == []

# --- Test 5: Role-Based Analytics Access Control ---
def test_analytics_role_rbac(client):
    headers_uploader = get_auth_header(client, "EMP_UP_TEST", "TestPass123!")
    headers_verifier = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")

    # Uploader hitting verifier analytics -> 403 Forbidden
    resp1 = client.get("/api/v1/analytics/verifier", headers=headers_uploader)
    assert resp1.status_code == 403

    resp2 = client.get("/api/v1/analytics/verifier/history", headers=headers_uploader)
    assert resp2.status_code == 403

    # Verifier hitting uploader analytics -> 403 Forbidden
    resp3 = client.get("/api/v1/analytics/uploader", headers=headers_verifier)
    assert resp3.status_code == 403
