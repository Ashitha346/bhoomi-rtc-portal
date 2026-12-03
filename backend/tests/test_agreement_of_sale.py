import os
import pymupdf
from PIL import Image, ImageDraw, ImageFont

from backend.app.models.agreement_of_sale import AgreementOfSaleRecord
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.document_field import DocumentField
from backend.app.models.employee import Employee
from backend.app.models.processing_job import ProcessingJob
from backend.app.models.rtc_record import RTCLandowner, RTCRecord
from backend.app.services.agreement_extraction_service import (
    AGREEMENT_DETAIL_FIELD_KEYS,
    AGREEMENT_ESTAMP_FIELD_KEYS,
    AGREEMENT_MANDATORY_FIELD_KEYS,
    AgreementOfSaleExtractor,
)
from backend.app.services.document_classifier import classify_document_type, normalize_document_type
from backend.app.worker import process_single_job


def _auth_headers(client, employee_id: str, password: str) -> dict:
    r = client.post("/api/v1/auth/login", json={"employee_id": employee_id, "password": password})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _create_sample_estamp_agreement_pdf(pdf_path: str) -> None:
    """Create a synthetic Karnataka Government e-Stamp Agreement of Sale PDF matching the real 2-column layout."""
    doc = pymupdf.open()
    p1 = doc.new_page(width=850, height=1200)
    p1.insert_text((280, 60), "INDIA NON JUDICIAL", fontsize=18)
    p1.insert_text((240, 95), "Government of Karnataka", fontsize=16)
    p1.insert_text((360, 130), "e-Stamp", fontsize=16)

    rows = [
        ("Certificate No.", "IN-KA300478108434791"),
        ("Certificate Issued Date", "10-Nov-2010 10:50 AM"),
        ("Account Reference", "NONACC (FI)/ kadopkc07/ BNG GPO/ KA-BA"),
        ("Unique Doc. Reference", "SUBIN-KAKADOPKC07603087586552501"),
        ("Purchased by", "G PRABHAKAR"),
        ("Description of Document", "Article 12 Bond"),
        ("Description", "AGREEMENT"),
        ("Consideration Price (Rs.)", "0 (Zero)"),
        ("First Party", "G. Prabhakar"),
        ("Second Party", "S. Gundaiah"),
        ("Stamp Duty Paid By", "G. Prabhakar"),
        ("Stamp Duty Amount(Rs.)", "200 (Two Hundred only)"),
    ]
    y = 200
    for lbl, val in rows:
        p1.insert_text((80, y), lbl, fontsize=12)
        p1.insert_text((360, y), f": {val}", fontsize=12)
        y += 32

    p1.insert_text((310, 660), "AGREEMENT OF SALE", fontsize=15)
    p1.insert_text(
        (80, 705),
        "This AGREEMENT OF SALE is made and executed on this 16th day of November Two Thousand Ten (16.11.2010).",
        fontsize=12,
    )
    p1.insert_text((80, 745), "BETWEEN:", fontsize=12)
    p1.insert_text((180, 765), "SRI. G. PRABHAKAR, S/o G. Obalesu, Bangalore.", fontsize=12)

    doc.save(pdf_path)
    doc.close()


def _create_kannada_agreement_image(out_path: str) -> None:
    """Create a bilingual Kannada + English e-Stamp Agreement of Sale PNG."""
    img = Image.new("RGB", (1500, 1200), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    ka_font = "C:/Windows/Fonts/Nirmala.ttc"
    if not os.path.exists(ka_font):
        ka_font = "C:/Windows/Fonts/NotoSansKannada-Regular.ttf"
    font_lg = ImageFont.truetype(ka_font, 28) if os.path.exists(ka_font) else ImageFont.load_default()
    font_md = ImageFont.truetype(ka_font, 23) if os.path.exists(ka_font) else ImageFont.load_default()

    lines = [
        "Government of Karnataka e-Stamp / ಕರ್ನಾಟಕ ಸರ್ಕಾರ ಇ-ಸ್ಟಾಂಪ್",
        "Certificate No.: IN-KA99001122334455K",
        "Certificate Issued Date: 20-Nov-2024 10:15 AM",
        "Account Reference: NONACC (FI)/ KA-MY",
        "Unique Doc. Reference: SUBIN-KAKA99887766",
        "Purchased by: Mahadevaiah",
        "Description of Document: Article 12 Bond",
        "Description: AGREEMENT",
        "Consideration Price (Rs.): 0",
        "First Party: Mahadevaiah",
        "Second Party: Basavaraju",
        "Stamp Duty Paid By: Mahadevaiah",
        "Stamp Duty Amount(Rs.): 1500",
        "Agreement of Sale / ಕ್ರಯದ ಕರಾರು ಪತ್ರ",
        "ಕರಾರು ದಿನಾಂಕ: 22-11-2024",
    ]
    y = 45
    for idx, line in enumerate(lines):
        draw.text((60, y), line, fill=(0, 0, 0), font=font_lg if idx == 0 else font_md)
        y += 68
    img.save(out_path)


def test_agreement_classifier_and_exact_14_fields_party_mapping():
    """Verify exact 14 fields (12 e-Stamp + 2 Agreement), First Party -> Seller, Second Party -> Buyer, no extras."""
    assert len(AGREEMENT_ESTAMP_FIELD_KEYS) == 12
    assert len(AGREEMENT_DETAIL_FIELD_KEYS) == 2
    assert len(AGREEMENT_MANDATORY_FIELD_KEYS) == 14
    assert normalize_document_type("AGREEMENT_OF_SALE") == "AGREEMENT_OF_SALE"

    dtype, conf, _ = classify_document_type(
        filename="scan.jpg",
        ocr_text="INDIA NON JUDICIAL Government of Karnataka e-Stamp Certificate No. IN-KA300478108434791 First Party G. Prabhakar Second Party S. Gundaiah AGREEMENT OF SALE",
    )
    assert dtype == "AGREEMENT_OF_SALE"
    assert conf >= 0.70

    # Simulate exact 2-column OCR bounding boxes matching Karnataka e-Stamp sample layout
    tokens = [
        {"text": "Certificate No.", "confidence": 0.96, "bbox": [[112, 375], [231, 375], [231, 402], [112, 402]]},
        {"text": "IN-KA300478108434791", "confidence": 0.95, "bbox": [[438, 377], [636, 377], [636, 401], [438, 401]]},
        {"text": "Certificate Issued Date", "confidence": 0.98, "bbox": [[111, 404], [300, 404], [300, 431], [111, 431]]},
        {"text": "10-N0v201010:50 AM", "confidence": 0.86, "bbox": [[428, 404], [634, 404], [634, 431], [428, 431]]},
        {"text": "Account Reference", "confidence": 1.0, "bbox": [[114, 435], [269, 435], [269, 455], [114, 455]]},
        {"text": "NONACC (FI)/ kadopkc07/ KA-BA", "confidence": 0.85, "bbox": [[421, 432], [811, 432], [811, 461], [421, 461]]},
        {"text": "Unique Doc. Reference", "confidence": 0.99, "bbox": [[110, 459], [304, 459], [304, 489], [110, 489]]},
        {"text": ":SUBIN-KAKADOPKC07603087586552501", "confidence": 0.89, "bbox": [[415, 462], [779, 462], [779, 488], [415, 488]]},
        {"text": "Purchased by", "confidence": 1.0, "bbox": [[110, 488], [229, 488], [229, 518], [110, 518]]},
        {"text": "G. Prabhakar", "confidence": 0.94, "bbox": [[436, 491], [571, 491], [571, 514], [436, 514]]},
        {"text": "Description of Document", "confidence": 0.97, "bbox": [[111, 518], [318, 518], [318, 544], [111, 544]]},
        {"text": ": Article 12 Bond", "confidence": 0.91, "bbox": [[414, 518], [567, 518], [567, 545], [414, 545]]},
        {"text": "Description", "confidence": 1.0, "bbox": [[112, 547], [208, 547], [208, 572], [112, 572]]},
        {"text": "AGREEMENT", "confidence": 0.97, "bbox": [[423, 548], [557, 548], [557, 572], [423, 572]]},
        {"text": "Consideration Price (Rs.)", "confidence": 0.93, "bbox": [[110, 573], [342, 573], [342, 601], [110, 601]]},
        {"text": "0", "confidence": 0.99, "bbox": [[436, 578], [457, 578], [457, 599], [436, 599]]},
        {"text": "(Zero)", "confidence": 0.88, "bbox": [[443, 607], [534, 607], [534, 635], [443, 635]]},
        {"text": "First Party", "confidence": 1.0, "bbox": [[112, 636], [200, 636], [200, 661], [112, 661]]},
        {"text": "G. Prabhakar", "confidence": 0.98, "bbox": [[438, 633], [572, 633], [572, 661], [438, 661]]},
        {"text": "Second Party", "confidence": 0.99, "bbox": [[110, 662], [227, 662], [227, 693], [110, 693]]},
        {"text": "S. Gundaiah", "confidence": 0.96, "bbox": [[437, 662], [561, 662], [561, 690], [437, 690]]},
        {"text": "Stamp Duty Paid By", "confidence": 0.99, "bbox": [[112, 693], [280, 693], [280, 720], [112, 720]]},
        {"text": "G. Prabhakar", "confidence": 0.98, "bbox": [[438, 694], [574, 694], [574, 717], [438, 717]]},
        {"text": "Stamp Duty Amount(Rs.)", "confidence": 1.0, "bbox": [[110, 719], [318, 719], [318, 749], [110, 749]]},
        {"text": "200", "confidence": 0.99, "bbox": [[437, 724], [474, 724], [474, 746], [437, 746]]},
        {"text": "(Two Hundred only)", "confidence": 0.91, "bbox": [[449, 758], [601, 758], [601, 778], [449, 778]]},
        {"text": "Please write or type below this line.", "confidence": 0.97, "bbox": [[427, 1034], [671, 1034], [671, 1058], [427, 1058]]},
        {"text": "AGREEMENT OF SALE", "confidence": 0.99, "bbox": [[442, 1078], [675, 1078], [675, 1109], [442, 1109]]},
        {"text": "executed on this 16 day of November Two Thousand Ten (16.11.2010).", "confidence": 0.98, "bbox": [[169, 1146], [811, 1146], [811, 1179], [169, 1179]]},
    ]
    raw_txt = "\n".join(t["text"] for t in tokens)
    res = AgreementOfSaleExtractor([{"page_number": 1, "raw_text": raw_txt, "bounding_boxes": tokens, "overall_confidence": 0.95}]).extract_all()

    assert set(res["fields"].keys()) == AGREEMENT_MANDATORY_FIELD_KEYS
    rv = res["record_values"]
    assert rv["certificate_number"] == "IN-KA300478108434791"
    assert rv["certificate_issue_date"] == "10-Nov-2010 10:50 AM"
    assert rv["account_reference"] == "NONACC (FI)/ kadopkc07/ KA-BA"
    assert rv["unique_document_reference"] == "SUBIN-KAKADOPKC07603087586552501"
    assert rv["purchased_by"] == "G. Prabhakar"
    assert rv["description_of_document"] == "Article 12 Bond"
    assert rv["description"] == "AGREEMENT"
    assert rv["consideration_price"] == "Rs. 0 (Zero)"
    assert rv["seller_name"] == "G. Prabhakar"  # First Party -> Seller
    assert rv["buyer_name"] == "S. Gundaiah"    # Second Party -> Buyer
    assert rv["stamp_duty_paid_by"] == "G. Prabhakar"
    assert rv["stamp_duty_amount"] == "Rs. 200 (Two Hundred only)"
    assert rv["agreement_type"] == "Agreement of Sale"
    assert rv["agreement_date"] == "16 November 2010"  # Distinct from Certificate Issued Date!


def test_agreement_of_sale_e2e_verification_and_reload(client, db_session, tmp_path):
    """Test upload -> worker OCR -> 14-field extraction -> correction -> verify -> reload persistence."""
    up_headers = _auth_headers(client, "EMP_UP_TEST", "TestPass123!")
    vr_headers = _auth_headers(client, "EMP_VR_TEST", "TestPass456!")
    up_emp = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()

    # Seed matching landowner G. Prabhakar on RTC to test reliable seller association
    existing_rtc_doc = Document(
        document_type="RTC",
        original_filename="existing_rtc.png",
        storage_path="dummy/rtc.png",
        file_hash="h_rtc_gp",
        mime_type="image/png",
        file_size=500,
        uploaded_by_id=up_emp.id,
        processing_status=ProcessingStatus.VERIFIED,
        verification_status=VerificationStatus.VERIFIED,
    )
    db_session.add(existing_rtc_doc)
    db_session.flush()
    rtc_rec = RTCRecord(document_id=existing_rtc_doc.id, survey_number="51", hissa_number="1", village="Audugodi")
    db_session.add(rtc_rec)
    db_session.flush()
    owner_row = RTCLandowner(rtc_record_id=rtc_rec.id, owner_name="G. Prabhakar", sequence_no=1)
    db_session.add(owner_row)
    db_session.commit()

    pdf_path = tmp_path / "karnataka_estamp_agreement.pdf"
    _create_sample_estamp_agreement_pdf(str(pdf_path))

    with open(pdf_path, "rb") as f:
        up_resp = client.post(
            "/api/v1/documents/upload",
            files={"file": ("karnataka_estamp_agreement.pdf", f, "application/pdf")},
            data={"document_type": "AUTO", "ocr_language": "en"},
            headers=up_headers,
        )
    assert up_resp.status_code == 201
    doc_id = up_resp.json()["id"]

    job = db_session.query(ProcessingJob).filter_by(document_id=doc_id).first()
    assert process_single_job(db_session, job) is True

    doc = db_session.query(Document).filter_by(id=doc_id).first()
    db_session.refresh(doc)
    assert doc.document_type == "AGREEMENT_OF_SALE"
    assert doc.processing_status == ProcessingStatus.PENDING_VERIFICATION

    fields = db_session.query(DocumentField).filter_by(document_id=doc_id).all()
    assert {f.field_key for f in fields} == AGREEMENT_MANDATORY_FIELD_KEYS

    ag = db_session.query(AgreementOfSaleRecord).filter_by(document_id=doc_id).first()
    assert ag is not None
    assert ag.certificate_number == "IN-KA300478108434791"
    assert ag.seller_name == "G. Prabhakar"
    assert ag.buyer_name == "S. Gundaiah"
    assert ag.agreement_type == "Agreement of Sale"
    assert ag.agreement_date == "16 November 2010"
    assert ag.certificate_issue_date != ag.agreement_date
    assert ag.matched_rtc_record_id == rtc_rec.id
    assert ag.matched_landowner_id == owner_row.id

    # Claim & verify workspace exposes exact 14 fields (no village/survey/hissa/extent clutter)
    assert client.post(f"/api/v1/verification/documents/{doc_id}/claim", headers=vr_headers).status_code == 200
    ws = client.get(f"/api/v1/verification/documents/{doc_id}", headers=vr_headers).json()
    assert len(ws["fields"]) == 14
    assert "village" not in ws["agreement_of_sale"]
    assert ws["agreement_of_sale"]["seller_name"] == "G. Prabhakar"
    assert ws["agreement_of_sale"]["buyer_name"] == "S. Gundaiah"

    # Premature submit (<14 confirmed) rejected
    bad_sub = client.post(
        f"/api/v1/verification/documents/{doc_id}/submit",
        json={"fields": [{"field_key": "seller_name", "corrected_value": "G. Prabhakar", "is_confirmed": True}]},
        headers=vr_headers,
    )
    assert bad_sub.status_code == 400

    # Correct Seller/Buyer & submit all 14 confirmed fields -> persists & reloads cleanly
    updated_payload = [
        {
            "field_key": f["field_key"],
            "corrected_value": (
                "G. Prabhakar (Corrected)"
                if f["field_key"] == "seller_name"
                else ("S. Gundaiah (Corrected)" if f["field_key"] == "buyer_name" else f["normalized_value"])
            ),
            "is_confirmed": True,
        }
        for f in ws["fields"]
    ]
    assert (
        client.post(
            f"/api/v1/verification/documents/{doc_id}/save-draft",
            json={"fields": updated_payload, "remarks": "Draft corrected"},
            headers=vr_headers,
        ).status_code
        == 200
    )
    sub_r = client.post(
        f"/api/v1/verification/documents/{doc_id}/submit",
        json={"fields": updated_payload, "remarks": "Verified all 14 fields"},
        headers=vr_headers,
    )
    assert sub_r.status_code == 200
    assert sub_r.json()["verification_status"] == "VERIFIED"

    # Reopen workspace and confirm Seller/Buyer corrections persisted in DB
    ws_reloaded = client.get(f"/api/v1/verification/documents/{doc_id}", headers=vr_headers).json()
    assert ws_reloaded["agreement_of_sale"]["is_verified"] is True
    assert ws_reloaded["agreement_of_sale"]["seller_name"] == "G. Prabhakar (Corrected)"
    assert ws_reloaded["agreement_of_sale"]["buyer_name"] == "S. Gundaiah (Corrected)"
    seller_field = next(f for f in ws_reloaded["fields"] if f["field_key"] == "seller_name")
    assert seller_field["corrected_value"] == "G. Prabhakar (Corrected)"


def test_kannada_agreement_and_blank_no_fabrication(client, db_session, tmp_path):
    """Test Kannada/mixed e-Stamp extraction and blank non-fabrication (<50% threshold) on unreadable image."""
    up_headers = _auth_headers(client, "EMP_UP_TEST", "TestPass123!")
    ka_path = tmp_path / "kannada_estamp.png"
    _create_kannada_agreement_image(str(ka_path))

    with open(ka_path, "rb") as f:
        r = client.post(
            "/api/v1/documents/upload",
            files={"file": ("kannada_estamp.png", f, "image/png")},
            data={"document_type": "AGREEMENT_OF_SALE", "ocr_language": "ka+en"},
            headers=up_headers,
        )
    assert r.status_code == 201
    doc_id = r.json()["id"]
    job = db_session.query(ProcessingJob).filter_by(document_id=doc_id).first()
    assert process_single_job(db_session, job) is True

    ag = db_session.query(AgreementOfSaleRecord).filter_by(document_id=doc_id).first()
    assert ag is not None
    assert ag.certificate_number is not None and "KA" in ag.certificate_number
    assert ag.seller_name == "Mahadevaiah"
    assert ag.buyer_name == "Basavaraju"

    # Blank/unreadable document -> all 14 fields stay None and requires_human_review=True (<50%)
    blank_img = Image.new("RGB", (900, 1200), color=(230, 230, 230))
    blank_path = tmp_path / "blank_agreement.png"
    blank_img.save(blank_path)
    with open(blank_path, "rb") as f:
        r2 = client.post(
            "/api/v1/documents/upload",
            files={"file": ("blank_agreement.png", f, "image/png")},
            data={"document_type": "AGREEMENT_OF_SALE", "ocr_language": "en"},
            headers=up_headers,
        )
    assert r2.status_code == 201
    deg_id = r2.json()["id"]
    job2 = db_session.query(ProcessingJob).filter_by(document_id=deg_id).first()
    assert process_single_job(db_session, job2) is True

    deg_fields = db_session.query(DocumentField).filter_by(document_id=deg_id).all()
    assert len(deg_fields) == 14
    assert all(f.requires_human_review for f in deg_fields)
    deg_ag = db_session.query(AgreementOfSaleRecord).filter_by(document_id=deg_id).first()
    assert deg_ag.seller_name is None
    assert deg_ag.buyer_name is None
    assert (deg_ag.overall_confidence or 0.0) < 0.50
