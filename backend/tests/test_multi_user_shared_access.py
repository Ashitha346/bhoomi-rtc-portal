import io
import os
from PIL import Image, ImageDraw

from backend.app.models.employee import Employee
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.document_field import DocumentField
from backend.app.models.ocr_result import OCRResult


LAPTOP1_ORIGIN = "http://192.168.1.10:5173"
LAPTOP2_ORIGIN = "http://192.168.1.20:5173"


def _login(client, employee_id: str, password: str, origin: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"employee_id": employee_id, "password": password},
        headers={"Origin": origin},
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == origin
    return resp.json()["access_token"]


def _make_sample_image_bytes() -> bytes:
    img = Image.new("RGB", (600, 400), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 580, 380], outline=(20, 20, 20), width=3)
    draw.text((40, 60), "Survey No 123/4  Village: Hebbal", fill=(10, 10, 10))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_lan_cors_preflight_allows_client_laptop_origins(client):
    resp = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "http://192.168.1.50:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,authorization",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://192.168.1.50:5173"
    assert resp.headers.get("access-control-allow-credentials") == "true"


def test_multi_laptop_uploaders_and_shared_verifier_visibility(client, db_session, tmp_path):
    # 1. Same credentials work across different laptops (origins)
    token_up1_laptop1 = _login(client, "EMP_UP_TEST", "TestPass123!", LAPTOP1_ORIGIN)
    token_up1_laptop2 = _login(client, "EMP_UP_TEST", "TestPass123!", LAPTOP2_ORIGIN)
    token_up2_laptop2 = _login(client, "EMP_UP_TEST2", "TestPass123!", LAPTOP2_ORIGIN)

    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token_up1_laptop1}", "Origin": LAPTOP1_ORIGIN},
    ).json()["employee_id"] == "EMP_UP_TEST"
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token_up1_laptop2}", "Origin": LAPTOP2_ORIGIN},
    ).json()["employee_id"] == "EMP_UP_TEST"

    # 2. Uploader A uploads from Laptop 1, Uploader B uploads from Laptop 2
    img_bytes = _make_sample_image_bytes()
    res_up_a = client.post(
        "/api/v1/documents/upload",
        data={"ocr_language": "en", "document_type": "RTC"},
        files={"file": ("laptop1_uploader_a.png", img_bytes, "image/png")},
        headers={"Authorization": f"Bearer {token_up1_laptop1}", "Origin": LAPTOP1_ORIGIN},
    )
    assert res_up_a.status_code == 201
    doc_a_id = res_up_a.json()["id"]

    # Slightly alter content so SHA-256 hash differs
    res_up_b = client.post(
        "/api/v1/documents/upload",
        data={"ocr_language": "en", "document_type": "RTC"},
        files={"file": ("laptop2_uploader_b.png", img_bytes + b"\x00", "image/png")},
        headers={"Authorization": f"Bearer {token_up2_laptop2}", "Origin": LAPTOP2_ORIGIN},
    )
    assert res_up_b.status_code == 201
    doc_b_id = res_up_b.json()["id"]

    # 3. Uploader isolation: each uploader sees only their own documents
    list_a = client.get(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {token_up1_laptop2}", "Origin": LAPTOP2_ORIGIN},
    ).json()
    assert {it["id"] for it in list_a["items"]} == {doc_a_id}

    list_b = client.get(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {token_up2_laptop2}", "Origin": LAPTOP2_ORIGIN},
    ).json()
    assert {it["id"] for it in list_b["items"]} == {doc_b_id}

    # Uploader A cannot access Uploader B's file/detail
    forbidden_detail = client.get(
        f"/api/v1/documents/{doc_b_id}",
        headers={"Authorization": f"Bearer {token_up1_laptop1}", "Origin": LAPTOP1_ORIGIN},
    )
    assert forbidden_detail.status_code == 403

    # 4. Simulate OCR completion into PENDING_VERIFICATION for both documents
    for doc_id in (doc_a_id, doc_b_id):
        doc_row = db_session.query(Document).filter(Document.id == doc_id).first()
        doc_row.processing_status = ProcessingStatus.PENDING_VERIFICATION
        doc_row.verification_status = VerificationStatus.PENDING_VERIFICATION
        db_session.add(
            OCRResult(
                document_id=doc_id,
                raw_text="Survey No 123/4 Village Hebbal",
                ocr_engine="PaddleOCR",
                overall_confidence=0.88,
            )
        )
        for key in ("survey_hissa", "landowners", "land_extent", "location", "mutation_number", "crops"):
            db_session.add(
                DocumentField(
                    document_id=doc_id,
                    field_key=key,
                    extracted_value=f"ext_{key}",
                    normalized_value=f"norm_{key}",
                    ocr_confidence=0.88,
                    validation_confidence=0.90,
                    requires_human_review=False,
                    page_number=1,
                )
            )
    db_session.commit()

    # 5. Verifier logs in from Laptop 1 and sees BOTH uploaders' docs with full uploader metadata
    token_vr_laptop1 = _login(client, "EMP_VR_TEST", "TestPass456!", LAPTOP1_ORIGIN)
    queue_res = client.get(
        "/api/v1/verification/queue",
        headers={"Authorization": f"Bearer {token_vr_laptop1}", "Origin": LAPTOP1_ORIGIN},
    )
    assert queue_res.status_code == 200
    queue_items = {it["id"]: it for it in queue_res.json()["items"]}
    assert doc_a_id in queue_items
    assert doc_b_id in queue_items
    assert queue_items[doc_a_id]["uploaded_by_employee_id"] == "EMP_UP_TEST"
    assert queue_items[doc_a_id]["uploader_name"] == "Uploader Test"
    assert queue_items[doc_b_id]["uploaded_by_employee_id"] == "EMP_UP_TEST2"
    assert queue_items[doc_b_id]["uploader_name"] == "Uploader Two"

    # 6. Verifier claims & verifies Uploader B's doc from Laptop 1
    claim_res = client.post(
        f"/api/v1/verification/documents/{doc_b_id}/claim",
        headers={"Authorization": f"Bearer {token_vr_laptop1}", "Origin": LAPTOP1_ORIGIN},
    )
    assert claim_res.status_code == 200

    submit_payload = {
        "fields": [
            {"field_key": key, "corrected_value": f"verified_{key}", "is_confirmed": True}
            for key in ("survey_hissa", "landowners", "land_extent", "location", "mutation_number", "crops")
        ],
        "remarks": "Verified from shared queue across laptops",
    }
    submit_res = client.post(
        f"/api/v1/verification/documents/{doc_b_id}/submit",
        json=submit_payload,
        headers={"Authorization": f"Bearer {token_vr_laptop1}", "Origin": LAPTOP1_ORIGIN},
    )
    assert submit_res.status_code == 200
    assert submit_res.json()["status"] == "VERIFIED"

    # 7. Same verifier logging in from Laptop 2 sees updated VERIFIED status & full activity tracking
    token_vr_laptop2 = _login(client, "EMP_VR_TEST", "TestPass456!", LAPTOP2_ORIGIN)
    all_docs_res = client.get(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {token_vr_laptop2}", "Origin": LAPTOP2_ORIGIN},
    )
    assert all_docs_res.status_code == 200
    docs_by_id = {it["id"]: it for it in all_docs_res.json()["items"]}
    assert {doc_a_id, doc_b_id}.issubset(docs_by_id.keys())

    verified_b = docs_by_id[doc_b_id]
    assert verified_b["uploader_name"] == "Uploader Two"
    assert verified_b["uploaded_by_employee_id"] == "EMP_UP_TEST2"
    assert verified_b["uploaded_at"] is not None
    assert verified_b["assigned_verifier_name"] == "Verifier Test"
    assert verified_b["assigned_verifier_employee_id"] == "EMP_VR_TEST"
    assert verified_b["verification_status"] == "VERIFIED"
    assert verified_b["verifier_name"] == "Verifier Test"
    assert verified_b["verifier_employee_id"] == "EMP_VR_TEST"
    assert verified_b["verified_at"] is not None

    # Workspace endpoint also exposes complete activity tracking
    ws_b = client.get(
        f"/api/v1/verification/documents/{doc_b_id}",
        headers={"Authorization": f"Bearer {token_vr_laptop2}", "Origin": LAPTOP2_ORIGIN},
    ).json()
    assert ws_b["uploader_name"] == "Uploader Two"
    assert ws_b["uploaded_by_employee_id"] == "EMP_UP_TEST2"
    assert ws_b["assigned_verifier_name"] == "Verifier Test"
    assert ws_b["assigned_verifier_employee_id"] == "EMP_VR_TEST"
    assert ws_b["verifier_name"] == "Verifier Test"
    assert ws_b["verifier_employee_id"] == "EMP_VR_TEST"
    assert ws_b["verified_at"] is not None

    # Uploader B on Laptop 2 sees the VERIFIED status update
    up2_docs = client.get(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {token_up2_laptop2}", "Origin": LAPTOP2_ORIGIN},
    ).json()["items"]
    assert up2_docs[0]["id"] == doc_b_id
    assert up2_docs[0]["verification_status"] == "VERIFIED"

    # 8. Rejected doc uploaded by Uploader A is also visible to Verifier (pending + verified + rejected)
    #    while Uploader B still cannot see it.
    u1_row = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    rejected_a = Document(
        document_type="RTC",
        original_filename="u1_rejected_scan.png",
        storage_path="/tmp/u1_rejected_scan.png",
        file_hash="rej_u1_scan_hash",
        mime_type="image/png",
        file_size=512,
        uploaded_by_id=u1_row.id,
        processing_status=ProcessingStatus.PROCESSING_FAILED,
        verification_status=VerificationStatus.FAILED,
    )
    db_session.add(rejected_a)
    db_session.commit()

    # Uploader B must only see Uploader B's document
    up2_after = client.get(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {token_up2_laptop2}", "Origin": LAPTOP2_ORIGIN},
    ).json()["items"]
    assert {it["id"] for it in up2_after} == {doc_b_id}
    assert client.get(
        f"/api/v1/documents/{rejected_a.id}",
        headers={"Authorization": f"Bearer {token_up2_laptop2}", "Origin": LAPTOP2_ORIGIN},
    ).status_code == 403

    # Verifier sees pending (doc_a), verified (doc_b), and rejected (rejected_a) via /documents & history?scope=all
    vr_docs = client.get(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {token_vr_laptop2}", "Origin": LAPTOP2_ORIGIN},
    ).json()["items"]
    assert {it["id"] for it in vr_docs} == {doc_a_id, doc_b_id, str(rejected_a.id)}

    vr_hist_all = client.get(
        "/api/v1/analytics/verifier/history?scope=all",
        headers={"Authorization": f"Bearer {token_vr_laptop1}", "Origin": LAPTOP1_ORIGIN},
    ).json()
    hist_by_id = {it["document_id"]: it for it in vr_hist_all["items"]}
    assert {doc_a_id, doc_b_id, str(rejected_a.id)}.issubset(hist_by_id.keys())
    assert hist_by_id[doc_a_id]["history_status"] == "pending"
    assert hist_by_id[doc_b_id]["history_status"] == "verified"
    assert hist_by_id[str(rejected_a.id)]["history_status"] == "rejected"
    assert hist_by_id[str(rejected_a.id)]["uploader_name"] == "Uploader Test"
    assert hist_by_id[str(rejected_a.id)]["uploader_employee_id"] == "EMP_UP_TEST"

    # Detail endpoint exposes uploader name & employee ID to Verifier
    detail_rej = client.get(
        f"/api/v1/documents/{rejected_a.id}",
        headers={"Authorization": f"Bearer {token_vr_laptop1}", "Origin": LAPTOP1_ORIGIN},
    ).json()
    assert detail_rej["uploader_name"] == "Uploader Test"
    assert detail_rej["uploaded_by_employee_id"] == "EMP_UP_TEST"
