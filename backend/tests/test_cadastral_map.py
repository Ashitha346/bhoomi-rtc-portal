import io
import os
import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from backend.app.models.employee import Employee
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.processing_job import ProcessingJob, JobStatus
from backend.app.models.cadastral_map import CadastralMap, CadastralParcel, RTCCadastralLink
from backend.app.models.rtc_record import RTCRecord, RTCLandowner
from backend.app.models.document_field import DocumentField
from backend.app.services.cadastral_extraction_service import (
    preprocess_cadastral_map,
    extract_parcel_geometries,
)
from backend.app.services.document_classifier import classify_document_type
from backend.app.worker import process_single_job
from backend.tests.test_ocr_worker import create_synthetic_rtc_image


def _auth_headers(client, employee_id="EMP_UP_TEST", password="TestPass123!"):
    r = client.post("/api/v1/auth/login", json={"employee_id": employee_id, "password": password})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def create_synthetic_cadastral_map(width: int = 1600, height: int = 1100) -> np.ndarray:
    """Render a clean cadastral village map image with closed parcel polygons, survey numbers, road, tank, scale, and North arrow."""
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font_path = "C:/Windows/Fonts/arial.ttf"
    if not os.path.exists(font_path):
        font_path = "C:/Windows/Fonts/Nirmala.ttc"
    font_lg = ImageFont.truetype(font_path, 28) if os.path.exists(font_path) else ImageFont.load_default()
    font_md = ImageFont.truetype(font_path, 24) if os.path.exists(font_path) else ImageFont.load_default()

    # Header metadata
    draw.text(
        (50, 30),
        "VILLAGE CADASTRAL MAP  District: Mysuru  Taluk: Hunsur  Hobli: Kasaba  Village: Kenchanahalli",
        fill=(0, 0, 0),
        font=font_md,
    )
    draw.text((50, 72), "Scale: 1:7920", fill=(0, 0, 0), font=font_md)

    # North arrow at top right
    draw.line([(1480, 145), (1480, 65)], fill=(0, 0, 0), width=4)
    draw.polygon([(1480, 50), (1465, 80), (1495, 80)], fill=(0, 0, 0))
    draw.text((1468, 152), "N", fill=(0, 0, 0), font=font_lg)

    # Parcel 1 (Survey 27/1 - irregular polygon)
    poly1 = [(140, 220), (620, 200), (660, 560), (160, 580)]
    draw.polygon(poly1, outline=(0, 0, 0), width=5)
    draw.text((310, 340), "27/1", fill=(0, 0, 0), font=font_lg)
    draw.text((290, 390), "4A 10G", fill=(0, 0, 0), font=font_md)

    # Parcel 2 (Survey 27/2 - adjacent parcel separated clearly)
    poly2 = [(740, 200), (1260, 230), (1220, 570), (730, 560)]
    draw.polygon(poly2, outline=(0, 0, 0), width=5)
    draw.text((920, 340), "27/2", fill=(0, 0, 0), font=font_lg)
    draw.text((905, 390), "2A 15G", fill=(0, 0, 0), font=font_md)

    # Parcel 3 (Survey 28 - lower polygon)
    poly3 = [(160, 660), (740, 650), (700, 960), (180, 940)]
    draw.polygon(poly3, outline=(0, 0, 0), width=5)
    draw.text((390, 780), "28", fill=(0, 0, 0), font=font_lg)
    draw.text((365, 830), "1A 20G", fill=(0, 0, 0), font=font_md)

    # Geographical features (Road & Water Tank)
    draw.line([(800, 620), (1420, 950)], fill=(0, 0, 0), width=3)
    draw.text((950, 740), "Village Road", fill=(0, 0, 0), font=font_md)
    draw.text((1120, 880), "Kere Tank", fill=(0, 0, 0), font=font_md)

    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def _png_bytes(bgr: np.ndarray) -> bytes:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="PNG")
    return buf.getvalue()


# --- 1. CV Geometry Extraction & Validation ---
def test_cadastral_parcel_geometry_extraction():
    map_img = create_synthetic_cadastral_map()
    prep, metrics = preprocess_cadastral_map(map_img, language="en")
    assert prep is not None

    cv_res = extract_parcel_geometries(prep)
    assert cv_res["boundary_extraction_status"] == "EXTRACTED"
    assert cv_res["geometry_confidence"] >= 0.60
    assert len(cv_res["parcels"]) >= 3
    for p in cv_res["parcels"]:
        assert p["is_valid_geometry"] is True
        assert p["geometry_geojson"]["type"] == "Polygon"
        assert p["pixel_area"] > 3000.0


# --- 2. Unreliable Boundary Handling (No Fabricated Polygons) ---
def test_cadastral_unreliable_boundaries_not_fabricated():
    # Blank/text-only image without closed parcel polygons
    blank = np.full((900, 1200, 3), 255, dtype=np.uint8)
    cv2.putText(blank, "Faded Village Map 27/1", (120, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (120, 120, 120), 2)
    cv_res = extract_parcel_geometries(blank)
    assert cv_res["boundary_extraction_status"] == "UNRELIABLE"
    assert cv_res["geometry_confidence"] == 0.0
    assert len(cv_res["parcels"]) == 0
    assert len(cv_res["warnings"]) >= 1


# --- 3. Auto Document Classifier (RTC vs Cadastral Map) ---
def test_auto_document_classifier():
    map_img = create_synthetic_cadastral_map()
    dtype_map, conf_map, _ = classify_document_type(
        filename="scan_01.png",
        ocr_text="VILLAGE CADASTRAL MAP District: Mysuru Scale: 1:7920 Village Road Kere Tank North",
        image=map_img,
    )
    assert dtype_map == "CADASTRAL_MAP"
    assert conf_map > 0.6

    rtc_img = create_synthetic_rtc_image()
    dtype_rtc, conf_rtc, _ = classify_document_type(
        filename="scan_02.png",
        ocr_text="FORM NO. 16 RECORD OF RIGHTS (RTC / PAHAANI) Survey No 142/3A Mutation No MR-45/2023",
        image=rtc_img,
    )
    assert dtype_rtc == "RTC"
    assert conf_rtc > 0.6


# --- 4. End-to-End Cadastral Upload, Worker Pipeline, Verification & RTC Comparison ---
def test_cadastral_upload_worker_verification_and_rtc_comparison(client, db_session):
    up_headers = _auth_headers(client, "EMP_UP_TEST", "TestPass123!")
    vr_headers = _auth_headers(client, "EMP_VR_TEST", "TestPass456!")

    # A. Upload Cadastral Map using AUTO document detection
    map_bytes = _png_bytes(create_synthetic_cadastral_map())
    up_resp = client.post(
        "/api/v1/documents/upload",
        files={"file": ("kenchanahalli_sketch.png", map_bytes, "image/png")},
        data={"document_type": "AUTO", "ocr_language": "en"},
        headers=up_headers,
    )
    assert up_resp.status_code == 201
    cad_doc_id = up_resp.json()["id"]
    assert up_resp.json()["document_type"] == "AUTO"

    job = db_session.query(ProcessingJob).filter_by(document_id=cad_doc_id).first()
    assert job is not None
    assert process_single_job(db_session, job) is True

    cad_doc = db_session.query(Document).filter_by(id=cad_doc_id).first()
    assert cad_doc.document_type == "CADASTRAL_MAP"
    assert cad_doc.processing_status == ProcessingStatus.PENDING_VERIFICATION

    # Verify CadastralMap & CadastralParcel persistence
    cmap = db_session.query(CadastralMap).filter_by(document_id=cad_doc_id).first()
    assert cmap is not None
    assert cmap.village and "Kenchanahalli" in cmap.village
    assert cmap.scale_text and "7920" in cmap.scale_text
    assert cmap.north_arrow_detected is True
    assert cmap.parcel_count >= 3
    assert len(cmap.roads) >= 1
    assert len(cmap.water_bodies) >= 1
    assert cmap.geojson_feature_collection["type"] == "FeatureCollection"

    parcels = db_session.query(CadastralParcel).filter_by(cadastral_map_id=cmap.id).all()
    survey_labels = {(p.survey_number, p.hissa_number) for p in parcels}
    assert ("27", "1") in survey_labels
    assert ("27", "2") in survey_labels
    assert ("28", None) in survey_labels

    # B. Verifier claims & verifies Cadastral Map
    claim_r = client.post(f"/api/v1/verification/documents/{cad_doc_id}/claim", headers=vr_headers)
    assert claim_r.status_code == 200

    ws_r = client.get(f"/api/v1/verification/documents/{cad_doc_id}", headers=vr_headers)
    assert ws_r.status_code == 200
    ws = ws_r.json()
    assert ws["document_type"] == "CADASTRAL_MAP"
    assert ws["cadastral_map"] is not None
    assert len(ws["fields"]) == 6

    submit_payload = {
        "fields": [{"field_key": f["field_key"], "corrected_value": f["normalized_value"] or "Verified", "is_confirmed": True} for f in ws["fields"]],
        "cadastral_metadata": {
            "district": "Mysuru",
            "taluk": "Hunsur",
            "hobli": "Kasaba",
            "village": "Kenchanahalli",
            "scale_text": "1:7920",
            "north_arrow_detected": True,
        },
        "remarks": "Verified cadastral map boundaries and labels",
    }
    sub_r = client.post(f"/api/v1/verification/documents/{cad_doc_id}/submit", json=submit_payload, headers=vr_headers)
    assert sub_r.status_code == 200
    assert sub_r.json()["verification_status"] == "VERIFIED"

    # C. RTC <-> Cadastral Comparison (Exact match, Village mismatch guard, Hissa/Extent mismatch)
    uploader = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()

    def _make_rtc(fname, survey, hissa, village, acres, guntas):
        d = Document(
            document_type="RTC",
            original_filename=fname,
            storage_path="dummy",
            file_hash="h_" + fname,
            mime_type="image/png",
            file_size=100,
            uploaded_by_id=uploader.id,
            processing_status=ProcessingStatus.PENDING_VERIFICATION,
            verification_status=VerificationStatus.PENDING_VERIFICATION,
        )
        db_session.add(d)
        db_session.flush()
        rec = RTCRecord(
            document_id=d.id,
            survey_number=survey,
            hissa_number=hissa,
            total_acres=acres,
            total_guntas=guntas,
            village=village,
            hobli="Kasaba",
            taluk="Hunsur",
        )
        db_session.add(rec)
        db_session.flush()
        db_session.add(RTCLandowner(rtc_record_id=rec.id, owner_name="Siddaiah", sequence_no=1))
        db_session.commit()
        return d.id

    rtc_match_id = _make_rtc("rtc_match.png", "27", "1", "Kenchanahalli", 4, 10)
    rtc_diff_village_id = _make_rtc("rtc_wrong_village.png", "27", "1", "Mugur", 4, 10)
    rtc_hissa_mismatch_id = _make_rtc("rtc_mismatch.png", "27", "3", "Kenchanahalli", 1, 0)

    # 1) Reliable match (same village + survey 27 + hissa 1 + extent 4A 10G)
    cmp_ok = client.post(
        "/api/v1/cadastral/compare",
        json={"rtc_document_id": rtc_match_id, "cadastral_document_id": cad_doc_id},
        headers=vr_headers,
    )
    assert cmp_ok.status_code == 200
    res_ok = cmp_ok.json()
    assert res_ok["match_status"] == "MATCHED"
    assert res_ok["match_confidence"] >= 0.85
    assert res_ok["matched_parcel_id"] is not None
    assert res_ok["matched_parcel_geojson"]["type"] == "Polygon"

    # 2) Same survey number in DIFFERENT village must NOT match
    cmp_diff = client.post(
        "/api/v1/cadastral/compare",
        json={"rtc_document_id": rtc_diff_village_id, "cadastral_document_id": cad_doc_id},
        headers=vr_headers,
    )
    assert cmp_diff.status_code == 200
    res_diff = cmp_diff.json()
    assert res_diff["match_status"] == "LOCATION_MISMATCH"
    assert res_diff["matched_parcel_id"] is None
    assert res_diff["match_confidence"] == 0.0

    # 3) Same village + survey 27 but mismatched hissa & extent
    cmp_part = client.post(
        "/api/v1/cadastral/compare",
        json={"rtc_document_id": rtc_hissa_mismatch_id, "cadastral_document_id": cad_doc_id},
        headers=vr_headers,
    )
    assert cmp_part.status_code == 200
    res_part = cmp_part.json()
    assert res_part["match_status"] == "PARTIAL_MISMATCH"
    assert len(res_part["mismatches"]) >= 1


def create_kannada_faded_rotated_cadastral_map() -> np.ndarray:
    """Create a faded, rotated Kannada village cadastral map to test orientation fix, preprocessing, and Kannada OCR."""
    width, height = 1600, 1100
    # Slightly dark faded grey paper background (tests faded enhancement & CLAHE)
    img = Image.new("RGB", (width, height), color=(225, 224, 218))
    draw = ImageDraw.Draw(img)
    ka_font_path = "C:/Windows/Fonts/NotoSansKannada-Regular.ttf"
    if not os.path.exists(ka_font_path):
        ka_font_path = "C:/Windows/Fonts/tunga.ttf"
    if not os.path.exists(ka_font_path):
        ka_font_path = "C:/Windows/Fonts/Nirmala.ttc"
    font_lg = ImageFont.truetype(ka_font_path, 30) if os.path.exists(ka_font_path) else ImageFont.load_default()
    font_md = ImageFont.truetype(ka_font_path, 26) if os.path.exists(ka_font_path) else ImageFont.load_default()

    draw.text(
        (60, 35),
        "ಗ್ರಾಮ ನಕ್ಷೆ   ಜಿಲ್ಲೆ: ಮೈಸೂರು   ತಾಲೂಕು: ಹುಣಸೂರು   ಗ್ರಾಮ: ಕೆಂಚನಹಳ್ಳಿ",
        fill=(65, 65, 65),
        font=font_md,
    )
    draw.text((60, 82), "ಅಳತೆ: 1:7920", fill=(65, 65, 65), font=font_md)

    # North arrow
    draw.line([(1460, 150), (1460, 65)], fill=(50, 50, 50), width=4)
    draw.polygon([(1460, 50), (1446, 80), (1474, 80)], fill=(50, 50, 50))
    draw.text((1448, 158), "ಉ", fill=(50, 50, 50), font=font_md)

    # Two parcels
    draw.polygon([(150, 230), (630, 210), (660, 590), (160, 600)], outline=(50, 50, 50), width=5)
    draw.text((310, 360), "27/1", fill=(45, 45, 45), font=font_lg)
    draw.text((285, 415), "3-10", fill=(45, 45, 45), font=font_md)

    draw.polygon([(740, 220), (1250, 240), (1210, 580), (735, 575)], outline=(50, 50, 50), width=5)
    draw.text((920, 365), "28/2", fill=(45, 45, 45), font=font_lg)

    # Road and lake labels in Kannada
    draw.line([(140, 660), (1280, 660)], fill=(55, 55, 55), width=5)
    draw.text((520, 675), "ಮುಖ್ಯ ರಸ್ತೆ", fill=(45, 45, 45), font=font_md)
    draw.polygon([(200, 770), (540, 770), (520, 960), (220, 960)], outline=(55, 55, 55), width=5)
    draw.text((330, 845), "ಕೆರೆ", fill=(45, 45, 45), font=font_lg)

    bgr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    # Rotate 90 degrees clockwise to exercise scanned orientation correction
    rotated = cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE)
    return rotated


def test_kannada_rotated_map_and_low_confidence_routing(client, db_session, tmp_path):
    """Verify scanned/rotated Kannada cadastral maps preprocess cleanly and <50% fields flag human review."""
    up_headers = _auth_headers(client, "EMP_UP_TEST", "TestPass123!")

    # 1. Rotated & faded Kannada cadastral map through upload + worker
    ka_img = create_kannada_faded_rotated_cadastral_map()
    pre_ka, ka_metrics = preprocess_cadastral_map(ka_img, language="ka")
    assert ka_metrics.get("preprocessing_applied")
    # Ensure preprocessing does not drop image dimensions unexpectedly
    assert pre_ka.shape[0] > 500 and pre_ka.shape[1] > 500

    ka_path = tmp_path / "kannada_rotated_map.png"
    cv2.imwrite(str(ka_path), ka_img)

    with open(ka_path, "rb") as f:
        r = client.post(
            "/api/v1/documents/upload",
            files={"file": ("kannada_rotated_map.png", f, "image/png")},
            data={"document_type": "AUTO", "ocr_language": "ka+en"},
            headers=up_headers,
        )
    assert r.status_code == 201
    doc_id = r.json()["id"]

    job = db_session.query(ProcessingJob).filter_by(document_id=doc_id).first()
    assert process_single_job(db_session, job) is True

    doc = db_session.query(Document).filter_by(id=doc_id).first()
    db_session.refresh(doc)
    assert doc.processing_status == ProcessingStatus.PENDING_VERIFICATION

    # Check cadastral record + parcels persisted
    cmap = db_session.query(CadastralMap).filter_by(document_id=doc_id).first()
    assert cmap is not None
    assert len(cmap.parcels) >= 2

    # 2. Blurry/faded blank-ish map drops OCR/combined confidence below 50% threshold -> routes to human review
    degraded = np.full((900, 1200, 3), 210, dtype=np.uint8)
    cv2.rectangle(degraded, (200, 200), (500, 500), (185, 185, 185), 2)
    degraded = cv2.GaussianBlur(degraded, (15, 15), 0)
    deg_path = tmp_path / "degraded_map.png"
    cv2.imwrite(str(deg_path), degraded)

    with open(deg_path, "rb") as f:
        r_deg = client.post(
            "/api/v1/documents/upload",
            files={"file": ("degraded_map.png", f, "image/png")},
            data={"document_type": "CADASTRAL_MAP", "ocr_language": "en"},
            headers=up_headers,
        )
    assert r_deg.status_code == 201
    deg_id = r_deg.json()["id"]

    job_deg = db_session.query(ProcessingJob).filter_by(document_id=deg_id).first()
    assert process_single_job(db_session, job_deg) is True

    doc_deg = db_session.query(Document).filter_by(id=deg_id).first()
    db_session.refresh(doc_deg)
    assert doc_deg.processing_status == ProcessingStatus.PENDING_VERIFICATION
    assert doc_deg.verification_status == VerificationStatus.PENDING_VERIFICATION
    deg_fields = db_session.query(DocumentField).filter_by(document_id=deg_id).all()
    assert len(deg_fields) == 6
    assert any(f.requires_human_review for f in deg_fields)
    cmap_deg = db_session.query(CadastralMap).filter_by(document_id=deg_id).first()
    assert cmap_deg is not None
    assert (cmap_deg.overall_confidence or 0.0) < 0.70
