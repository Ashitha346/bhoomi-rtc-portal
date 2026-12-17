import io
from datetime import datetime, timezone
from PIL import Image, ImageDraw

from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.document_field import DocumentField
from backend.app.models.employee import Employee, EmployeeRole, EmployeeStatus
from backend.app.models.ocr_result import OCRResult
from backend.app.services.auth_service import hash_password


def _login(client, employee_id: str, password: str) -> dict:
    resp = client.post(
        "/api/v1/auth/login",
        json={"employee_id": employee_id, "password": password},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _create_admin(db_session) -> Employee:
    admin = Employee(
        employee_id="EMP_ADMIN_TEST",
        full_name="Admin Test",
        role=EmployeeRole.ADMIN,
        password_hash=hash_password("AdminPass789!"),
        status=EmployeeStatus.ACTIVE,
    )
    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)
    return admin


def _sample_png(tag: bytes = b"") -> bytes:
    img = Image.new("RGB", (500, 350), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([15, 15, 485, 335], outline=(0, 0, 0), width=2)
    draw.text((30, 50), "Survey No 77 Village Hebbal", fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue() + tag


def test_admin_rbac_strictly_blocks_uploader_and_verifier(client, db_session):
    _create_admin(db_session)
    h_up = _login(client, "EMP_UP_TEST", "TestPass123!")
    h_vr = _login(client, "EMP_VR_TEST", "TestPass456!")
    h_ad = _login(client, "EMP_ADMIN_TEST", "AdminPass789!")

    # Uploader and Verifier cannot access admin-only endpoints
    for hdrs in (h_up, h_vr):
        assert client.get("/api/v1/admin/overview", headers=hdrs).status_code == 403
        assert client.get("/api/v1/admin/documents", headers=hdrs).status_code == 403
        assert client.get("/api/v1/admin/documents/nonexistent", headers=hdrs).status_code == 403

    # Unauthenticated -> 401
    assert client.get("/api/v1/admin/overview").status_code == 401

    # Admin can access admin APIs
    assert client.get("/api/v1/admin/overview", headers=h_ad).status_code == 200
    assert client.get("/api/v1/admin/documents", headers=h_ad).status_code == 200

    # Admin cannot invoke uploader upload or verifier queue endpoints directly
    assert client.get("/api/v1/verification/queue", headers=h_ad).status_code == 403
    assert client.post(
        "/api/v1/documents/upload",
        data={"ocr_language": "en", "document_type": "RTC"},
        files={"file": ("a.png", _sample_png(), "image/png")},
        headers=h_ad,
    ).status_code == 403


def test_admin_dashboard_end_to_end_multi_role_activity_and_filters(client, db_session):
    _create_admin(db_session)
    h_up1 = _login(client, "EMP_UP_TEST", "TestPass123!")
    h_up2 = _login(client, "EMP_UP_TEST2", "TestPass123!")
    h_vr1 = _login(client, "EMP_VR_TEST", "TestPass456!")
    h_ad = _login(client, "EMP_ADMIN_TEST", "AdminPass789!")

    # 1. Uploader 1 uploads RTC, Uploader 2 uploads Cadastral Map & Agreement of Sale
    r1 = client.post(
        "/api/v1/documents/upload",
        data={"ocr_language": "en", "document_type": "RTC"},
        files={"file": ("u1_rtc.png", _sample_png(b"1"), "image/png")},
        headers=h_up1,
    )
    assert r1.status_code == 201
    doc1_id = r1.json()["id"]

    r2 = client.post(
        "/api/v1/documents/upload",
        data={"ocr_language": "en", "document_type": "CADASTRAL_MAP"},
        files={"file": ("u2_map.png", _sample_png(b"2"), "image/png")},
        headers=h_up2,
    )
    assert r2.status_code == 201
    doc2_id = r2.json()["id"]

    u2 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST2").first()
    rejected_doc = Document(
        document_type="AGREEMENT_OF_SALE",
        original_filename="u2_rejected.pdf",
        storage_path="/tmp/u2_rejected.pdf",
        file_hash="rej_hash_1",
        mime_type="application/pdf",
        file_size=1024,
        uploaded_by_id=u2.id,
        processing_status=ProcessingStatus.PROCESSING_FAILED,
        verification_status=VerificationStatus.FAILED,
        uploaded_at=datetime.now(timezone.utc),
    )
    db_session.add(rejected_doc)

    # Mark doc1 and doc2 OCR ready
    for doc_id in (doc1_id, doc2_id):
        doc = db_session.query(Document).filter(Document.id == doc_id).first()
        doc.processing_status = ProcessingStatus.PENDING_VERIFICATION
        doc.verification_status = VerificationStatus.PENDING_VERIFICATION
        db_session.add(
            OCRResult(
                document_id=doc_id,
                raw_text="Survey No 77 Village Hebbal",
                ocr_engine="PaddleOCR",
                overall_confidence=0.89,
            )
        )
        for k in ("survey_hissa", "landowners", "land_extent", "location", "mutation_number", "crops"):
            db_session.add(
                DocumentField(
                    document_id=doc_id,
                    field_key=k,
                    extracted_value=f"ext_{k}",
                    normalized_value=f"norm_{k}",
                    ocr_confidence=0.89,
                    validation_confidence=0.90,
                    requires_human_review=False,
                    page_number=1,
                )
            )
    db_session.commit()

    # 2. Verifier claims and verifies Uploader 1's RTC document
    assert client.post(f"/api/v1/verification/documents/{doc1_id}/claim", headers=h_vr1).status_code == 200
    submit_res = client.post(
        f"/api/v1/verification/documents/{doc1_id}/submit",
        json={
            "fields": [
                {"field_key": k, "corrected_value": f"ok_{k}", "is_confirmed": True}
                for k in ("survey_hissa", "landowners", "land_extent", "location", "mutation_number", "crops")
            ],
            "remarks": "Verified by EMP_VR_TEST",
        },
        headers=h_vr1,
    )
    assert submit_res.status_code == 200

    # 3. Admin overview reflects all uploaders, verifier, doc types, verified & rejected counts
    ov = client.get("/api/v1/admin/overview", headers=h_ad).json()
    assert ov["total_uploaded"] == 3
    assert ov["total_processed"] == 2
    assert ov["total_verified"] == 1
    assert ov["total_pending_verification"] == 1
    assert ov["total_rejected"] == 1
    assert ov["document_type_counts"]["RTC"] == 1
    assert ov["document_type_counts"]["CADASTRAL_MAP"] == 1
    assert ov["document_type_counts"]["AGREEMENT_OF_SALE"] == 1

    up_act = {a["employee_id"]: a for a in ov["uploader_activity"]}
    assert up_act["EMP_UP_TEST"]["total_uploaded"] == 1
    assert up_act["EMP_UP_TEST"]["verified_count"] == 1
    assert up_act["EMP_UP_TEST2"]["total_uploaded"] == 2
    assert up_act["EMP_UP_TEST2"]["pending_count"] == 1
    assert up_act["EMP_UP_TEST2"]["rejected_count"] == 1

    vr_act = {a["employee_id"]: a for a in ov["verifier_activity"]}
    assert vr_act["EMP_VR_TEST"]["verified_count"] == 1

    # 4. Admin document records table contains documents from ALL uploaders with uploader & verifier names
    all_docs = client.get("/api/v1/admin/documents", headers=h_ad).json()
    assert all_docs["total"] == 3
    by_id = {d["id"]: d for d in all_docs["items"]}

    d1 = by_id[doc1_id]
    assert d1["uploader_name"] == "Uploader Test"
    assert d1["uploader_employee_id"] == "EMP_UP_TEST"
    assert d1["verifier_name"] == "Verifier Test"
    assert d1["verifier_employee_id"] == "EMP_VR_TEST"
    assert d1["verified_at"] is not None
    assert d1["admin_status"] == "VERIFIED"

    assert by_id[doc2_id]["uploader_employee_id"] == "EMP_UP_TEST2"
    assert by_id[doc2_id]["admin_status"] == "PENDING"
    assert by_id[str(rejected_doc.id)]["admin_status"] == "REJECTED"

    # 5. Filters & search (uploader, verifier, type, status, Employee ID / Document ID search)
    f_up2 = client.get("/api/v1/admin/documents?uploader=EMP_UP_TEST2", headers=h_ad).json()
    assert f_up2["total"] == 2

    f_vr1 = client.get("/api/v1/admin/documents?verifier=EMP_VR_TEST", headers=h_ad).json()
    assert f_vr1["total"] == 1
    assert f_vr1["items"][0]["id"] == doc1_id

    f_type = client.get("/api/v1/admin/documents?document_type=CADASTRAL_MAP", headers=h_ad).json()
    assert f_type["total"] == 1
    assert f_type["items"][0]["id"] == doc2_id

    f_rej = client.get("/api/v1/admin/documents?status=REJECTED", headers=h_ad).json()
    assert f_rej["total"] == 1
    assert f_rej["items"][0]["id"] == str(rejected_doc.id)

    s_doc = client.get(f"/api/v1/admin/documents?q={doc2_id[:8]}", headers=h_ad).json()
    assert s_doc["total"] == 1
    assert s_doc["items"][0]["id"] == doc2_id

    s_emp = client.get("/api/v1/admin/documents?q=EMP_VR_TEST", headers=h_ad).json()
    assert s_emp["total"] == 1
    assert s_emp["items"][0]["id"] == doc1_id

    # 6. Admin document detail includes fields & verification history
    detail = client.get(f"/api/v1/admin/documents/{doc1_id}", headers=h_ad).json()
    assert detail["uploader_employee_id"] == "EMP_UP_TEST"
    assert detail["verifier_employee_id"] == "EMP_VR_TEST"
    assert len(detail["fields"]) == 6
    assert len(detail["verification_history"]) >= 6

    # 7. Uploader isolation still enforced
    assert client.get(f"/api/v1/documents/{doc2_id}", headers=h_up1).status_code == 403
