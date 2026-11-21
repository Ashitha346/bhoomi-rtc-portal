import io
import fitz
from PIL import Image
import pytest

from backend.app.config import settings
from backend.app.models.document import Document, ProcessingStatus
from backend.app.models.processing_job import ProcessingJob, JobStatus
from backend.app.models.audit_log import AuditLog

def get_auth_header(client, employee_id="EMP_UP_TEST", password="TestPass123!"):
    resp = client.post(
        "/api/v1/auth/login",
        json={"employee_id": employee_id, "password": password},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}

def create_valid_jpeg(width=300, height=300) -> bytes:
    img = Image.new("RGB", (width, height), color=(200, 220, 240))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()

def create_valid_png(width=300, height=300) -> bytes:
    img = Image.new("RGBA", (width, height), color=(255, 100, 50, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

def create_valid_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 50), "Karnataka Land Records - RTC Pahani")
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes

# --- Test 1: Valid JPG Upload ---
def test_upload_valid_jpg(client, db_session):
    headers = get_auth_header(client, "EMP_UP_TEST")
    jpeg_bytes = create_valid_jpeg(400, 400)
    
    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("sample_rtc.jpg", jpeg_bytes, "image/jpeg")},
        data={"document_type": "RTC"},
        headers=headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["document_type"] == "RTC"
    assert data["original_filename"] == "sample_rtc.jpg"
    assert data["processing_status"] == "OCR_PENDING"
    assert data["file_size"] == len(jpeg_bytes)
    assert "id" in data

    doc_id = data["id"]
    # Check database persistence
    db_doc = db_session.query(Document).filter_by(id=doc_id).first()
    assert db_doc is not None
    assert db_doc.mime_type == "image/jpeg"
    assert db_doc.processing_status == ProcessingStatus.OCR_PENDING

    # Check processing job enqueued
    job = db_session.query(ProcessingJob).filter_by(document_id=doc_id).first()
    assert job is not None
    assert job.status == JobStatus.PENDING

    # Check audit log
    audit = db_session.query(AuditLog).filter_by(action="DOCUMENT_UPLOADED", employee_code_attempted="EMP_UP_TEST").order_by(AuditLog.created_at.desc()).first()
    assert audit is not None
    assert audit.details.get("filename") == "sample_rtc.jpg"

# --- Test 2: Valid PNG Upload ---
def test_upload_valid_png(client, db_session):
    headers = get_auth_header(client, "EMP_UP_TEST")
    png_bytes = create_valid_png(300, 300)

    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("record_sheet.png", png_bytes, "image/png")},
        data={"document_type": "RTC"},
        headers=headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["processing_status"] == "OCR_PENDING"
    assert data["original_filename"] == "record_sheet.png"

# --- Test 3: Valid PDF Upload ---
def test_upload_valid_pdf(client, db_session):
    headers = get_auth_header(client, "EMP_UP_TEST")
    pdf_bytes = create_valid_pdf()

    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("official_pahani.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "RTC"},
        headers=headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["processing_status"] == "OCR_PENDING"
    assert data["original_filename"] == "official_pahani.pdf"

# --- Test 4: Corrupted Image File ---
def test_upload_corrupted_file(client, db_session):
    headers = get_auth_header(client, "EMP_UP_TEST")
    corrupted_bytes = b"\xff\xd8\xff\xe0" + b"Corrupted garbage data not a real jpeg" * 20

    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("broken_scan.jpg", corrupted_bytes, "image/jpeg")},
        data={"document_type": "RTC"},
        headers=headers,
    )
    assert response.status_code == 400
    data = response.json()["detail"]
    assert data["error_code"] in ["CORRUPTED_IMAGE", "CORRUPT_OR_UNREADABLE_FILE"]
    assert "message_en" in data
    assert "message_ka" in data

    # Verify audit log recorded the failure
    audit = db_session.query(AuditLog).filter_by(action="DOCUMENT_UPLOAD_FAILED", employee_code_attempted="EMP_UP_TEST").order_by(AuditLog.created_at.desc()).first()
    assert audit is not None
    assert audit.details.get("error_code") in ["CORRUPTED_IMAGE", "CORRUPT_OR_UNREADABLE_FILE"]

# --- Test 5: Renamed Executable (Magic Byte Check) ---
def test_upload_renamed_exe(client, db_session):
    headers = get_auth_header(client, "EMP_UP_TEST")
    exe_bytes = b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 400

    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("trojan_hidden.png", exe_bytes, "image/png")},
        data={"document_type": "RTC"},
        headers=headers,
    )
    assert response.status_code == 400
    data = response.json()["detail"]
    assert data["error_code"] in ["MIME_MISMATCH", "UNSUPPORTED_TYPE"]
    assert "message_en" in data
    assert "message_ka" in data

    # Verify audit log
    audit = db_session.query(AuditLog).filter_by(action="DOCUMENT_UPLOAD_FAILED", employee_code_attempted="EMP_UP_TEST").order_by(AuditLog.created_at.desc()).first()
    assert audit is not None

# --- Test 6: Oversized File ---
def test_upload_oversized_file(client, monkeypatch):
    headers = get_auth_header(client, "EMP_UP_TEST")
    # Temporarily set max file size to 500 bytes to test limit without allocating large memory
    monkeypatch.setattr(settings, "MAX_FILE_SIZE_BYTES", 500)

    pdf_bytes = create_valid_pdf()  # Default fitz pdf is ~800+ bytes
    assert len(pdf_bytes) > 500

    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("too_large.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "RTC"},
        headers=headers,
    )
    assert response.status_code == 400
    data = response.json()["detail"]
    assert data["error_code"] == "FILE_TOO_LARGE"
    assert "message_en" in data
    assert "message_ka" in data

# --- Test 7: Invalid Document Type Restriction ---
def test_upload_invalid_document_type(client):
    headers = get_auth_header(client, "EMP_UP_TEST")
    pdf_bytes = create_valid_pdf()

    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("test.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "AADHAAR"},
        headers=headers,
    )
    assert response.status_code == 400
    data = response.json()["detail"]
    assert data["error_code"] == "INVALID_DOCUMENT_TYPE"
    assert "Only 'RTC'" in data["message_en"]

# --- Test 8: Unauthenticated File Download Attempt ---
def test_unauthenticated_file_download(client):
    # Try downloading without Authorization header
    response = client.get("/api/v1/documents/00000000-0000-0000-0000-000000000000/file")
    assert response.status_code == 401

# --- Test 9: Role-Restricted & Isolated File Access ---
def test_role_restricted_file_access(client):
    headers_uploader1 = get_auth_header(client, "EMP_UP_TEST")
    headers_uploader2 = get_auth_header(client, "EMP_UP_TEST2")
    headers_verifier = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")

    # Uploader 1 uploads a file
    jpeg_bytes = create_valid_jpeg(300, 300)
    upload_resp = client.post(
        "/api/v1/documents/upload",
        files={"file": ("private_land.jpg", jpeg_bytes, "image/jpeg")},
        data={"document_type": "RTC"},
        headers=headers_uploader1,
    )
    assert upload_resp.status_code == 201
    doc_id = upload_resp.json()["id"]

    # Uploader 1 (owner) can download their own document
    owner_resp = client.get(f"/api/v1/documents/{doc_id}/file", headers=headers_uploader1)
    assert owner_resp.status_code == 200
    assert owner_resp.content == jpeg_bytes

    # Uploader 2 cannot download Uploader 1's document (403 Forbidden)
    other_uploader_resp = client.get(f"/api/v1/documents/{doc_id}/file", headers=headers_uploader2)
    assert other_uploader_resp.status_code == 403

    # Verifier can access and download any document (200 OK)
    verifier_resp = client.get(f"/api/v1/documents/{doc_id}/file", headers=headers_verifier)
    assert verifier_resp.status_code == 200
    assert verifier_resp.content == jpeg_bytes

# --- Test 10: Uploader Analytics Endpoint ---
def test_uploader_analytics(client):
    headers_uploader = get_auth_header(client, "EMP_UP_TEST")
    
    # Check empty initial state
    init_resp = client.get("/api/v1/analytics/uploader", headers=headers_uploader)
    assert init_resp.status_code == 200
    assert init_resp.json()["total_uploaded"] == 0

    # Upload a document
    jpeg_bytes = create_valid_jpeg(300, 300)
    upload_resp = client.post(
        "/api/v1/documents/upload",
        files={"file": ("analytics_test.jpg", jpeg_bytes, "image/jpeg")},
        data={"document_type": "RTC"},
        headers=headers_uploader,
    )
    assert upload_resp.status_code == 201

    # Query analytics after upload
    response = client.get("/api/v1/analytics/uploader", headers=headers_uploader)
    assert response.status_code == 200
    data = response.json()
    assert data["total_uploaded"] == 1
    assert data["uploaded_today"] == 1
    assert data["uploaded_this_week"] == 1
    assert data["uploaded_this_month"] == 1
    assert data["pending_ocr"] == 1
    assert "status_counts" in data
    assert data["status_counts"]["OCR_PENDING"] == 1

# --- Test 11: Document Listing and Search ---
def test_document_listing(client):
    headers_uploader = get_auth_header(client, "EMP_UP_TEST")
    
    # Check empty initial listing
    empty_resp = client.get("/api/v1/documents?page=1&page_size=10", headers=headers_uploader)
    assert empty_resp.status_code == 200
    assert empty_resp.json()["total"] == 0
    assert empty_resp.json()["items"] == []

    # Upload a document
    png_bytes = create_valid_png(300, 300)
    upload_resp = client.post(
        "/api/v1/documents/upload",
        files={"file": ("listing_test.png", png_bytes, "image/png")},
        data={"document_type": "RTC"},
        headers=headers_uploader,
    )
    assert upload_resp.status_code == 201

    # List documents
    response = client.get("/api/v1/documents?page=1&page_size=10", headers=headers_uploader)
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["original_filename"] == "listing_test.png"
    assert data["items"][0]["processing_status"] == "OCR_PENDING"
