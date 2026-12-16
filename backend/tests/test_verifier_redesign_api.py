from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from backend.app.models.employee import Employee
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.document_field import DocumentField
from backend.app.models.ocr_result import OCRResult
from backend.app.models.verification_history import VerificationHistory
from backend.app.models.audit_log import AuditLog


def get_auth_header(client, employee_id="EMP_VR_TEST", password="TestPass456!"):
    resp = client.post(
        "/api/v1/auth/login",
        json={"employee_id": employee_id, "password": password},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _make_doc(
    db_session,
    uploader,
    *,
    filename="sample.pdf",
    doc_type="RTC",
    proc_status=ProcessingStatus.PENDING_VERIFICATION,
    ver_status=VerificationStatus.PENDING_VERIFICATION,
    assigned_verifier_id=None,
    claimed_at=None,
    uploaded_at=None,
    updated_at=None,
    low_fields=0,
    overall_conf=0.85,
):
    now = datetime.now(timezone.utc)
    doc = Document(
        document_type=doc_type,
        original_filename=filename,
        storage_path=f"/tmp/{filename}",
        file_hash=f"hash_{filename}_{proc_status.value}",
        mime_type="application/pdf",
        file_size=2048,
        uploaded_by_id=uploader.id,
        assigned_verifier_id=assigned_verifier_id,
        claimed_at=claimed_at,
        uploaded_at=uploaded_at or now,
        updated_at=updated_at or now,
        processing_status=proc_status,
        verification_status=ver_status,
    )
    db_session.add(doc)
    db_session.flush()

    keys = [
        "survey_hissa",
        "landowners",
        "land_extent",
        "location",
        "mutation_number",
        "crops",
    ]
    for idx, k in enumerate(keys):
        is_low = idx < low_fields
        db_session.add(
            DocumentField(
                document_id=doc.id,
                field_key=k,
                extracted_value=f"ext_{k}",
                normalized_value=f"norm_{k}",
                ocr_confidence=0.31 if is_low else 0.91,
                validation_confidence=0.9,
                requires_human_review=is_low,
            )
        )

    db_session.add(
        OCRResult(
            document_id=doc.id,
            raw_text="sample text",
            ocr_engine="PaddleOCR",
            overall_confidence=overall_conf,
        )
    )
    db_session.flush()
    return doc


def test_queue_filters_exclusions_and_sorting(client, db_session):
    u1 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    u2 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST2").first()
    v1 = db_session.query(Employee).filter_by(employee_id="EMP_VR_TEST").first()
    v2 = db_session.query(Employee).filter_by(employee_id="EMP_VR_TEST2").first()

    d_avail = _make_doc(db_session, u1, filename="avail_rtc.pdf", doc_type="RTC", low_fields=1)
    d_mine = _make_doc(
        db_session,
        u2,
        filename="mine_cad.pdf",
        doc_type="CADASTRAL_MAP",
        proc_status=ProcessingStatus.UNDER_VERIFICATION,
        ver_status=VerificationStatus.UNDER_VERIFICATION,
        assigned_verifier_id=v1.id,
        low_fields=4,
    )
    d_other = _make_doc(
        db_session,
        u1,
        filename="other_verifier.pdf",
        proc_status=ProcessingStatus.UNDER_VERIFICATION,
        ver_status=VerificationStatus.UNDER_VERIFICATION,
        assigned_verifier_id=v2.id,
    )
    d_failed = _make_doc(
        db_session,
        u1,
        filename="failed_scan.pdf",
        proc_status=ProcessingStatus.PROCESSING_FAILED,
        ver_status=VerificationStatus.FAILED,
    )
    db_session.commit()

    headers_v1 = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")

    # Base queue excludes other verifier & failed docs
    res = client.get("/api/v1/verification/queue", headers=headers_v1)
    assert res.status_code == 200
    data = res.json()
    ids = {it["id"] for it in data["items"]}
    assert str(d_avail.id) in ids
    assert str(d_mine.id) in ids
    assert str(d_other.id) not in ids
    assert str(d_failed.id) not in ids

    # Filter claim_group=mine
    res_mine = client.get("/api/v1/verification/queue?claim_group=mine", headers=headers_v1)
    assert [it["id"] for it in res_mine.json()["items"]] == [str(d_mine.id)]
    assert res_mine.json()["items"][0]["claimed_by_me"] is True
    assert res_mine.json()["items"][0]["uploaded_by_employee_id"] == "EMP_UP_TEST2"

    # Filter claim_group=available & sort by fields_to_check desc
    res_avail = client.get("/api/v1/verification/queue?claim_group=available", headers=headers_v1)
    assert [it["id"] for it in res_avail.json()["items"]] == [str(d_avail.id)]

    # Filter by document_type
    res_type = client.get("/api/v1/verification/queue?document_type=CADASTRAL_MAP", headers=headers_v1)
    assert [it["id"] for it in res_type.json()["items"]] == [str(d_mine.id)]


def test_verifier_analytics_per_verifier_ist_and_avg_threshold(client, db_session):
    u1 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    v1 = db_session.query(Employee).filter_by(employee_id="EMP_VR_TEST").first()
    v2 = db_session.query(Employee).filter_by(employee_id="EMP_VR_TEST2").first()

    now = datetime.now(timezone.utc)
    # 2 verified docs for v1 (< 3 threshold -> avg must be None)
    for idx in range(2):
        _make_doc(
            db_session,
            u1,
            filename=f"v1_done_{idx}.pdf",
            proc_status=ProcessingStatus.VERIFIED,
            ver_status=VerificationStatus.VERIFIED,
            assigned_verifier_id=v1.id,
            claimed_at=now - timedelta(minutes=10),
            updated_at=now - timedelta(minutes=8),
        )
    # 1 doc verified by v2 (must NOT count in v1's stats)
    _make_doc(
        db_session,
        u1,
        filename="v2_done.pdf",
        proc_status=ProcessingStatus.VERIFIED,
        ver_status=VerificationStatus.VERIFIED,
        assigned_verifier_id=v2.id,
        claimed_at=now - timedelta(minutes=10),
        updated_at=now - timedelta(minutes=5),
    )
    # 1 queued flagged doc
    _make_doc(db_session, u1, filename="queued_flag.pdf", low_fields=2)
    db_session.commit()

    headers_v1 = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")
    resp1 = client.get("/api/v1/analytics/verifier", headers=headers_v1)
    assert resp1.status_code == 200
    d1 = resp1.json()
    assert d1["verified"] == 2
    assert d1["pending_verification"] == 1
    assert d1["needs_correction"] == 1
    assert d1["average_verification_time_seconds"] is None
    assert d1["average_verification_time_formatted"] is None
    assert len(d1["verified_per_day"]) == 14
    assert d1["status_breakdown"]["verified"] == 2
    assert len(d1["awaiting_review"]) == 1

    # Add 3rd verified doc for v1 (>= 3 threshold -> avg must be computed)
    _make_doc(
        db_session,
        u1,
        filename="v1_done_3.pdf",
        proc_status=ProcessingStatus.VERIFIED,
        ver_status=VerificationStatus.VERIFIED,
        assigned_verifier_id=v1.id,
        claimed_at=now - timedelta(minutes=6),
        updated_at=now - timedelta(minutes=3),
    )
    db_session.commit()

    resp2 = client.get("/api/v1/analytics/verifier", headers=headers_v1)
    d2 = resp2.json()
    assert d2["verified"] == 3
    assert d2["average_verification_time_seconds"] is not None
    assert d2["average_verification_time_seconds"] > 0
    assert d2["average_verification_time_formatted"] is not None


def test_verifier_history_scoping_no_assigned_verifier_and_filters(client, db_session):
    u1 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    u2 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST2").first()
    v1 = db_session.query(Employee).filter_by(employee_id="EMP_VR_TEST").first()
    v2 = db_session.query(Employee).filter_by(employee_id="EMP_VR_TEST2").first()

    now = datetime.now(timezone.utc)
    d_ver = _make_doc(
        db_session,
        u1,
        filename="hist_verified.pdf",
        proc_status=ProcessingStatus.VERIFIED,
        ver_status=VerificationStatus.VERIFIED,
        assigned_verifier_id=v1.id,
        updated_at=now,
    )
    d_sent = _make_doc(
        db_session,
        u2,
        filename="hist_sentback.pdf",
        proc_status=ProcessingStatus.REUPLOAD_REQUIRED,
        ver_status=VerificationStatus.FAILED,
        assigned_verifier_id=None,
    )
    db_session.add(
        VerificationHistory(
            document_id=d_sent.id,
            verifier_id=v1.id,
            field_key="Blurry or unreadable",
            action="REQUEST_CLEARER_SCAN",
            remarks="Blurry scan",
            created_at=now,
        )
    )
    # Unassigned queued doc & failed doc without verifier & v2 verified doc -> must NEVER appear
    _make_doc(db_session, u1, filename="unassigned_pending.pdf")
    _make_doc(
        db_session,
        u1,
        filename="ocr_failed_only.pdf",
        proc_status=ProcessingStatus.PROCESSING_FAILED,
        ver_status=VerificationStatus.FAILED,
    )
    _make_doc(
        db_session,
        u1,
        filename="v2_verified.pdf",
        proc_status=ProcessingStatus.VERIFIED,
        ver_status=VerificationStatus.VERIFIED,
        assigned_verifier_id=v2.id,
    )
    db_session.commit()

    headers_v1 = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")
    resp = client.get("/api/v1/analytics/verifier/history", headers=headers_v1)
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["total"] == 2
    returned_ids = {it["document_id"] for it in payload["items"]}
    assert returned_ids == {str(d_ver.id), str(d_sent.id)}

    # Assert Assigned verifier keys never exist in response
    for item in payload["items"]:
        assert "assigned_verifier_id" not in item
        assert "assigned_verifier_name" not in item

    # Filter status=sent_back & IST today
    ist_today = now.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
    res_sb = client.get(
        f"/api/v1/analytics/verifier/history?status=sent_back&date_from={ist_today}&date_to={ist_today}",
        headers=headers_v1,
    )
    assert res_sb.json()["total"] == 1
    assert res_sb.json()["items"][0]["document_id"] == str(d_sent.id)
    assert res_sb.json()["items"][0]["history_status"] == "sent_back"

    # Filter uploaded_by=EMP_UP_TEST
    res_up = client.get(
        "/api/v1/analytics/verifier/history?uploaded_by=EMP_UP_TEST",
        headers=headers_v1,
    )
    assert res_up.json()["total"] == 1
    assert res_up.json()["items"][0]["document_id"] == str(d_ver.id)


def test_not_on_document_explicit_null_and_clearer_scan_reason(client, db_session):
    u1 = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    doc = _make_doc(db_session, u1, filename="null_field_rtc.pdf")
    doc2 = _make_doc(db_session, u1, filename="blurry_scan.pdf")
    db_session.commit()

    headers_v1 = get_auth_header(client, "EMP_VR_TEST", "TestPass456!")
    headers_up = get_auth_header(client, "EMP_UP_TEST", "TestPass123!")

    # Claim doc & save draft with "crops" marked not_on_document=True
    assert client.post(f"/api/v1/verification/documents/{doc.id}/claim", headers=headers_v1).status_code == 200
    draft_resp = client.post(
        f"/api/v1/verification/documents/{doc.id}/save-draft",
        json={
            "fields": [
                {"field_key": "survey_hissa", "corrected_value": "45/2", "is_confirmed": True},
                {"field_key": "crops", "corrected_value": None, "is_confirmed": True, "not_on_document": True},
            ]
        },
        headers=headers_v1,
    )
    assert draft_resp.status_code == 200

    ws = client.get(f"/api/v1/verification/documents/{doc.id}", headers=headers_v1).json()
    crops_f = next(f for f in ws["fields"] if f["field_key"] == "crops")
    assert crops_f["corrected_value"] is None
    assert crops_f["not_on_document"] is True

    # Submit verification with crops not_on_document=True -> explicit None saved + history entry
    submit_payload = {
        "fields": [
            {"field_key": "survey_hissa", "corrected_value": "45/2", "is_confirmed": True},
            {"field_key": "landowners", "corrected_value": "Ravi", "is_confirmed": True},
            {"field_key": "land_extent", "corrected_value": "2.00.00", "is_confirmed": True},
            {"field_key": "location", "corrected_value": "Ramohalli, Kengeri, South", "is_confirmed": True},
            {"field_key": "mutation_number", "corrected_value": "MR 12", "is_confirmed": True},
            {"field_key": "crops", "corrected_value": None, "is_confirmed": True, "not_on_document": True},
        ]
    }
    sub_resp = client.post(
        f"/api/v1/verification/documents/{doc.id}/submit",
        json=submit_payload,
        headers=headers_v1,
    )
    assert sub_resp.status_code == 200

    db_session.expire_all()
    crops_db = db_session.query(DocumentField).filter_by(document_id=doc.id, field_key="crops").first()
    assert crops_db.corrected_value is None
    not_on_doc_hist = db_session.query(VerificationHistory).filter_by(
        document_id=doc.id, field_key="crops", action="NOT_ON_DOCUMENT"
    ).all()
    assert len(not_on_doc_hist) >= 1
    assert not_on_doc_hist[-1].new_value is None

    # Uploader forbidden from clearer scan endpoint
    assert client.post(
        f"/api/v1/verification/documents/{doc2.id}/request-clearer-scan",
        json={"reason": "Blurry or unreadable", "remarks": "Cannot read survey column"},
        headers=headers_up,
    ).status_code == 403

    # Verifier requests clearer scan -> REUPLOAD_REQUIRED + uploader gets friendly message with reason
    cs_resp = client.post(
        f"/api/v1/verification/documents/{doc2.id}/request-clearer-scan",
        json={"reason": "Blurry or unreadable", "remarks": "Scan is out of focus"},
        headers=headers_v1,
    )
    assert cs_resp.status_code == 200
    assert cs_resp.json()["processing_status"] == "REUPLOAD_REQUIRED"

    db_session.expire_all()
    d2_db = db_session.query(Document).filter_by(id=doc2.id).first()
    assert d2_db.processing_status == ProcessingStatus.REUPLOAD_REQUIRED
    assert d2_db.assigned_verifier_id is None
    assert db_session.query(AuditLog).filter_by(action="CLEARER_SCAN_REQUESTED").first() is not None

    up_detail = client.get(f"/api/v1/documents/{doc2.id}", headers=headers_up).json()
    assert up_detail["failure_message_en"] == "A clearer scan is needed: Blurry or unreadable"
