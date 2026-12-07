import io
from datetime import datetime, timedelta, timezone, date
import fitz
from PIL import Image
import pytest

from backend.app.config import settings
from backend.app.models.employee import Employee
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.document_field import DocumentField
from backend.app.models.rtc_record import RTCRecord
from backend.app.models.processing_job import ProcessingJob, JobStatus
from backend.app.models.verification_history import VerificationHistory
from backend.app.services.status_service import get_app_tz


def _auth_header(client, employee_id="EMP_UP_TEST", password="TestPass123!"):
    resp = client.post(
        "/api/v1/auth/login",
        json={"employee_id": employee_id, "password": password},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _make_jpg(width=260, height=260) -> bytes:
    img = Image.new("RGB", (width, height), color=(210, 230, 200))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _make_png(width=260, height=260) -> bytes:
    img = Image.new("RGB", (width, height), color=(190, 220, 180))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=400, height=500)
    page.insert_text((36, 48), "Sample RTC Document")
    data = doc.tobytes()
    doc.close()
    return data


def test_upload_config_and_download_formats(client):
    up_headers = _auth_header(client, "EMP_UP_TEST", "TestPass123!")
    cfg_resp = client.get("/api/v1/documents/config", headers=up_headers)
    assert cfg_resp.status_code == 200
    cfg = cfg_resp.json()
    assert cfg["max_file_size_bytes"] == settings.MAX_FILE_SIZE_BYTES
    assert set(cfg["allowed_extensions"]) == {".jpg", ".jpeg", ".png", ".pdf"}
    assert cfg["timezone"] == settings.APP_TIMEZONE

    # Verify exact document_types order and bilingual labels from single backend source (no AUTO, no "sale deed")
    doc_types = cfg["document_types"]
    assert [dt["id"] for dt in doc_types] == ["RTC", "CADASTRAL_MAP", "AGREEMENT_OF_SALE"]
    assert [dt["label_en"] for dt in doc_types] == ["RTC / Pahani", "Cadastral map", "Agreement of sale"]
    assert all(dt["label_ka"] for dt in doc_types)
    assert "AUTO" not in [dt["id"] for dt in doc_types]
    assert "sale deed" not in str(doc_types).lower()

    # Upload all 3 allowed document types (and JPG/PNG/PDF formats) and verify authenticated download
    for fname, mime, payload, doc_type in [
        ("test_a.jpg", "image/jpeg", _make_jpg(), "RTC"),
        ("test_b.png", "image/png", _make_png(), "CADASTRAL_MAP"),
        ("test_c.pdf", "application/pdf", _make_pdf(), "AGREEMENT_OF_SALE"),
    ]:
        up = client.post(
            "/api/v1/documents/upload",
            files={"file": (fname, payload, mime)},
            data={"document_type": doc_type, "ocr_language": "en"},
            headers=up_headers,
        )
        assert up.status_code == 201
        body = up.json()
        assert body["document_type"] == doc_type
        assert body["verification_status"] == "NOT_STARTED"
        assert body["lifecycle_status"] == "OCR_PENDING"

        dl = client.get(f"/api/v1/documents/{body['id']}/file", headers=up_headers)
        assert dl.status_code == 200
        assert dl.content == payload

    # Reject any type not in the allowed list
    bad = client.post(
        "/api/v1/documents/upload",
        files={"file": ("bad.pdf", _make_pdf(), "application/pdf")},
        data={"document_type": "SALE_DEED", "ocr_language": "en"},
        headers=up_headers,
    )
    assert bad.status_code == 400
    detail = bad.json()["detail"]
    assert detail["error_code"] == "INVALID_DOCUMENT_TYPE"
    assert "'RTC'" in detail["message_en"]
    assert "'CADASTRAL_MAP'" in detail["message_en"]
    assert "'AGREEMENT_OF_SALE'" in detail["message_en"]


def test_list_endpoint_filters_sorting_pagination_and_isolation(client, db_session):
    u1 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    u2 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST2").first()
    v1 = db_session.query(Employee).filter_by(employee_id="EMP_VR_TEST").first()

    up1_headers = _auth_header(client, "EMP_UP_TEST", "TestPass123!")

    # Use explicit IST boundary timestamp:
    # 2026-12-06 19:00 UTC == 2026-12-07 00:30 IST (falls on 2026-12-07 in IST!)
    ts_dec7_ist = datetime(2026, 12, 6, 19, 0, tzinfo=timezone.utc)
    ts_dec5_ist = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)
    ts_dec4_ist = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)

    d_ver = Document(
        document_type="RTC",
        original_filename="alpha_verified.pdf",
        storage_path="/tmp/alpha.pdf",
        file_hash="h_alpha",
        mime_type="application/pdf",
        file_size=5000,
        uploaded_by_id=u1.id,
        assigned_verifier_id=v1.id,
        processing_status=ProcessingStatus.VERIFIED,
        verification_status=VerificationStatus.VERIFIED,
        uploaded_at=ts_dec7_ist,
        updated_at=ts_dec7_ist + timedelta(hours=1),
    )
    d_prog = Document(
        document_type="RTC",
        original_filename="beta_awaiting.png",
        storage_path="/tmp/beta.png",
        file_hash="h_beta",
        mime_type="image/png",
        file_size=2000,
        uploaded_by_id=u1.id,
        processing_status=ProcessingStatus.PENDING_VERIFICATION,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
        uploaded_at=ts_dec5_ist,
    )
    d_fail = Document(
        document_type="RTC",
        original_filename="gamma_failed.jpg",
        storage_path="/tmp/gamma.jpg",
        file_hash="h_gamma",
        mime_type="image/jpeg",
        file_size=9000,
        uploaded_by_id=u1.id,
        processing_status=ProcessingStatus.PROCESSING_FAILED,
        verification_status=VerificationStatus.FAILED,
        uploaded_at=ts_dec4_ist,
    )
    d_other = Document(
        document_type="RTC",
        original_filename="other_uploader_secret.pdf",
        storage_path="/tmp/other.pdf",
        file_hash="h_other",
        mime_type="application/pdf",
        file_size=1200,
        uploaded_by_id=u2.id,
        processing_status=ProcessingStatus.VERIFIED,
        verification_status=VerificationStatus.VERIFIED,
        uploaded_at=ts_dec7_ist,
    )

    db_session.add_all([d_ver, d_prog, d_fail, d_other])
    db_session.flush()
    db_session.add(
        ProcessingJob(
            document_id=d_fail.id,
            status=JobStatus.FAILED,
            error_message="Traceback: cv2.error unreadable scan blur",
        )
    )
    db_session.commit()

    # 1. Own documents only + verifier identity hidden from uploader
    res_all = client.get("/api/v1/documents?page=1&page_size=10", headers=up1_headers)
    assert res_all.status_code == 200
    body_all = res_all.json()
    assert body_all["total"] == 3
    names = [item["original_filename"] for item in body_all["items"]]
    assert "other_uploader_secret.pdf" not in names
    for item in body_all["items"]:
        assert item["assigned_verifier_id"] is None

    # 2. Search by ID prefix
    id_prefix = d_prog.id[:8]
    res_q_id = client.get(f"/api/v1/documents?q={id_prefix}", headers=up1_headers)
    assert res_q_id.status_code == 200
    assert res_q_id.json()["total"] == 1
    assert res_q_id.json()["items"][0]["id"] == d_prog.id

    # 3. Search by filename + status_group filter
    res_att = client.get("/api/v1/documents?status_group=attention", headers=up1_headers)
    assert res_att.status_code == 200
    assert res_att.json()["total"] == 1
    att_item = res_att.json()["items"][0]
    assert att_item["badge_status"] == "FAILED"
    assert att_item["failure_message_en"] is not None
    assert "Traceback" not in att_item["failure_message_en"]

    # 4. IST inclusive date filtering: Dec 7 IST must match alpha_verified.pdf (uploaded 19:00 UTC Dec 6)
    res_ist = client.get(
        "/api/v1/documents?date_from=2026-12-07&date_to=2026-12-07",
        headers=up1_headers,
    )
    assert res_ist.status_code == 200
    assert res_ist.json()["total"] == 1
    assert res_ist.json()["items"][0]["original_filename"] == "alpha_verified.pdf"

    # 5. Sorting & pagination
    res_sort = client.get(
        "/api/v1/documents?sort_by=size&sort_dir=desc&page=1&page_size=2",
        headers=up1_headers,
    )
    assert res_sort.status_code == 200
    assert res_sort.json()["total"] == 3
    assert len(res_sort.json()["items"]) == 2
    assert res_sort.json()["items"][0]["original_filename"] == "gamma_failed.jpg"


def test_stats_endpoint_partitions_ist_and_14_days(client, db_session):
    u1 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    up_headers = _auth_header(client, "EMP_UP_TEST", "TestPass123!")
    vr_headers = _auth_header(client, "EMP_VR_TEST", "TestPass456!")

    # Verifier cannot call uploader analytics endpoint
    assert client.get("/api/v1/analytics/uploader", headers=vr_headers).status_code == 403

    tz = get_app_tz()
    now_utc = datetime.now(timezone.utc)
    today_ist = now_utc.astimezone(tz).date()
    today_early_ist_utc = datetime.combine(today_ist, datetime.min.time(), tzinfo=tz).astimezone(timezone.utc) + timedelta(minutes=5)

    docs = [
        Document(
            document_type="RTC",
            original_filename="s_ver.pdf",
            storage_path="/tmp/s1.pdf",
            file_hash="sh1",
            mime_type="application/pdf",
            file_size=100,
            uploaded_by_id=u1.id,
            processing_status=ProcessingStatus.VERIFIED,
            verification_status=VerificationStatus.VERIFIED,
            uploaded_at=today_early_ist_utc,
        ),
        Document(
            document_type="RTC",
            original_filename="s_wait.pdf",
            storage_path="/tmp/s2.pdf",
            file_hash="sh2",
            mime_type="application/pdf",
            file_size=100,
            uploaded_by_id=u1.id,
            processing_status=ProcessingStatus.UNDER_VERIFICATION,
            verification_status=VerificationStatus.UNDER_VERIFICATION,
            uploaded_at=today_early_ist_utc,
        ),
        Document(
            document_type="RTC",
            original_filename="s_ocr.pdf",
            storage_path="/tmp/s3.pdf",
            file_hash="sh3",
            mime_type="application/pdf",
            file_size=100,
            uploaded_by_id=u1.id,
            processing_status=ProcessingStatus.OCR_PROCESSING,
            verification_status=VerificationStatus.NOT_STARTED,
            uploaded_at=now_utc - timedelta(days=3),
        ),
        Document(
            document_type="RTC",
            original_filename="s_fail.pdf",
            storage_path="/tmp/s4.pdf",
            file_hash="sh4",
            mime_type="application/pdf",
            file_size=100,
            uploaded_by_id=u1.id,
            processing_status=ProcessingStatus.REUPLOAD_REQUIRED,
            verification_status=VerificationStatus.REPROCESS_REQUIRED,
            uploaded_at=now_utc - timedelta(days=20),
        ),
    ]
    db_session.add_all(docs)
    db_session.commit()

    resp = client.get("/api/v1/analytics/uploader", headers=up_headers)
    assert resp.status_code == 200
    stats = resp.json()

    assert stats["timezone"] == "Asia/Kolkata"
    assert stats["total_uploaded"] == 4
    assert stats["uploaded_today"] == 2

    # Group partitions sum to total
    grp = stats["group_counts"]
    assert grp["verified"] == 1
    assert grp["in_progress"] == 2
    assert grp["attention"] == 1
    assert grp["verified"] + grp["in_progress"] + grp["attention"] == stats["total_uploaded"]

    # Badge counts sum to total
    badges = stats["badge_counts"]
    assert badges["VERIFIED"] == 1
    assert badges["AWAITING_VERIFICATION"] == 1
    assert badges["OCR_PROCESSING"] == 1
    assert badges["FAILED"] == 1
    assert sum(badges.values()) == stats["total_uploaded"]

    # 14 zero-filled days in IST ending today
    daily = stats["daily_uploads"]
    assert len(daily) == 14
    assert daily[-1]["is_today"] is True
    assert daily[-1]["date"] == today_ist.isoformat()
    assert daily[-1]["count"] == 2
    assert sum(d["count"] for d in daily) == 3  # 4th doc was 20 days ago


def test_details_endpoint_no_extracted_values_and_status_fix(client, db_session):
    u1 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    u2 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST2").first()
    v1 = db_session.query(Employee).filter_by(employee_id="EMP_VR_TEST").first()

    up1_headers = _auth_header(client, "EMP_UP_TEST", "TestPass123!")
    up2_headers = _auth_header(client, "EMP_UP_TEST2", "TestPass123!")

    # Legacy failed document whose DB verification_status was erroneously PENDING_VERIFICATION
    legacy_failed = Document(
        document_type="RTC",
        original_filename="legacy_broken.pdf",
        storage_path="/tmp/legacy.pdf",
        file_hash="leg1",
        mime_type="application/pdf",
        file_size=4096,
        uploaded_by_id=u1.id,
        assigned_verifier_id=v1.id,
        processing_status=ProcessingStatus.PROCESSING_FAILED,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )
    # Verified document with RTCRecord + DocumentField that MUST NOT leak to uploader
    verified_doc = Document(
        document_type="RTC",
        original_filename="verified_secret.pdf",
        storage_path="/tmp/ver.pdf",
        file_hash="ver1",
        mime_type="application/pdf",
        file_size=8192,
        uploaded_by_id=u1.id,
        assigned_verifier_id=v1.id,
        processing_status=ProcessingStatus.VERIFIED,
        verification_status=VerificationStatus.VERIFIED,
    )
    db_session.add_all([legacy_failed, verified_doc])
    db_session.flush()

    db_session.add(
        ProcessingJob(
            document_id=legacy_failed.id,
            status=JobStatus.FAILED,
            error_message="ZeroDivisionError: stack trace internal secret",
        )
    )
    db_session.add(
        RTCRecord(
            document_id=verified_doc.id,
            survey_number="99",
            village="SecretVillage",
        )
    )
    db_session.add(
        DocumentField(
            document_id=verified_doc.id,
            field_key="survey_hissa",
            extracted_value="99/1",
            normalized_value="99/1",
            ocr_confidence=0.95,
            validation_confidence=0.95,
        )
    )
    db_session.add(
        VerificationHistory(
            document_id=verified_doc.id,
            verifier_id=v1.id,
            action="VERIFIED",
            remarks="Verified ok",
        )
    )
    db_session.commit()

    # 1. Failed document NEVER reports PENDING_VERIFICATION and hides raw stack trace
    r_fail = client.get(f"/api/v1/documents/{legacy_failed.id}", headers=up1_headers)
    assert r_fail.status_code == 200
    fail_data = r_fail.json()
    assert fail_data["lifecycle_status"] == "PROCESSING_FAILED"
    assert fail_data["verification_status"] != "PENDING_VERIFICATION"
    assert fail_data["verification_status"] == "FAILED"
    assert fail_data["badge_status"] == "FAILED"
    assert fail_data["failure_message_en"] == "The page could not be read. Please upload a clearer scan."
    assert "error_message" not in fail_data
    assert "ZeroDivisionError" not in str(fail_data)

    # 2. Details endpoint excludes extracted values and verifier identity
    r_ver = client.get(f"/api/v1/documents/{verified_doc.id}", headers=up1_headers)
    assert r_ver.status_code == 200
    ver_data = r_ver.json()
    assert ver_data["badge_status"] == "VERIFIED"
    assert ver_data["verified_at"] is not None
    assert "fields" not in ver_data
    assert "rtc_record" not in ver_data
    assert "assigned_verifier_id" not in ver_data
    assert "assigned_verifier_name" not in ver_data
    assert "SecretVillage" not in str(ver_data)
    assert [s["key"] for s in ver_data["timeline"]] == [
        "uploaded",
        "ocr_completed",
        "awaiting_verification",
        "verified",
    ]

    # 3. Other uploader cannot view details (403 Forbidden)
    r_forbidden = client.get(f"/api/v1/documents/{verified_doc.id}", headers=up2_headers)
    assert r_forbidden.status_code == 403
