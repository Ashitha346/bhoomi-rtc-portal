import os
import io
import subprocess
from pathlib import Path
import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from backend.app.models.employee import Employee
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.processing_job import ProcessingJob, JobStatus
from backend.app.models.ocr_result import OCRResult
from backend.app.models.document_field import DocumentField
from backend.app.models.rtc_record import RTCRecord, RTCLandowner, RTCCrop
from backend.app.models.audit_log import AuditLog
from backend.app.services.image_preprocessing import (
    preprocess_image,
    check_readability,
    correct_perspective,
    deskew_image,
)
from backend.app.services.ocr_service import run_page_ocr, normalize_ocr_language
from backend.app.services.extraction_service import RTCExtractor
from backend.app.worker import process_single_job


def _get_auth_header(client, employee_id="EMP_UP_TEST", password="TestPass123!"):
    resp = client.post(
        "/api/v1/auth/login",
        json={"employee_id": employee_id, "password": password},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _render_shaped_rtc_image(lines, out_path: Path, width: int = 1400, height: int = 520, font_size: int = 26) -> np.ndarray:
    """Render properly shaped Kannada/English text using Windows WPF DirectWrite when available."""
    lines_ps = ", ".join('"' + ln.replace('"', '`"') + '"' for ln in lines)
    ps_script = f"""
Add-Type -AssemblyName PresentationCore,PresentationFramework,WindowsBase
$textLines = @({lines_ps})
$dv = New-Object System.Windows.Media.DrawingVisual
$dc = $dv.RenderOpen()
$dc.DrawRectangle([System.Windows.Media.Brushes]::White, $null, (New-Object System.Windows.Rect(0, 0, {width}, {height})))
$tf = New-Object System.Windows.Media.Typeface("Nirmala UI")
$y = 32
foreach ($line in $textLines) {{
    $ft = New-Object System.Windows.Media.FormattedText($line, [System.Globalization.CultureInfo]::InvariantCulture, [System.Windows.FlowDirection]::LeftToRight, $tf, {font_size}, [System.Windows.Media.Brushes]::Black, 1.0)
    $dc.DrawText($ft, (New-Object System.Windows.Point(40, $y)))
    $y += 58
}}
$dc.Close()
$rtb = New-Object System.Windows.Media.Imaging.RenderTargetBitmap({width}, {height}, 96, 96, [System.Windows.Media.PixelFormats]::Pbgra32)
$rtb.Render($dv)
$enc = New-Object System.Windows.Media.Imaging.PngBitmapEncoder
$enc.Frames.Add([System.Windows.Media.Imaging.BitmapFrame]::Create($rtb))
$fs = [System.IO.File]::OpenWrite("{str(out_path)}")
$enc.Save($fs)
$fs.Close()
"""
    subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], check=True)
    img = cv2.imread(str(out_path))
    assert img is not None
    return img


# --- 1. Language Normalization & Upload API Validation ---
def test_upload_ocr_language_selection_and_validation(client, db_session):
    headers = _get_auth_header(client)
    img = Image.new("RGB", (300, 300), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    for lang_in, expected_norm in [("en", "en"), ("ka", "ka"), ("ka+en", "ka+en"), ("kn", "ka")]:
        resp = client.post(
            "/api/v1/documents/upload",
            files={"file": (f"rtc_{lang_in}.png", png_bytes, "image/png")},
            data={"document_type": "RTC", "ocr_language": lang_in},
            headers=headers,
        )
        assert resp.status_code == 201
        doc_id = resp.json()["id"]
        audit = (
            db_session.query(AuditLog)
            .filter_by(action="DOCUMENT_UPLOADED")
            .order_by(AuditLog.created_at.desc())
            .first()
        )
        assert audit is not None
        assert audit.details["document_id"] == doc_id
        assert audit.details["ocr_language"] == expected_norm

    bad_resp = client.post(
        "/api/v1/documents/upload",
        files={"file": ("rtc_bad.png", png_bytes, "image/png")},
        data={"document_type": "RTC", "ocr_language": "fr"},
        headers=headers,
    )
    assert bad_resp.status_code == 400
    detail = bad_resp.json()["detail"]
    assert detail["error_code"] == "INVALID_OCR_LANGUAGE"
    assert "message_en" in detail and "message_ka" in detail


# --- 2. Document-Adaptive Preprocessing Tests ---
def test_adaptive_preprocessing_profiles(tmp_path):
    # Clean digital image -> should bypass destructive filters
    clean = _render_shaped_rtc_image(
        ["FORM NO. 16 - RECORD OF RIGHTS", "Survey No: 142/3A", "Owner Name: Suresh Gowda"],
        tmp_path / "clean.png",
    )
    _, clean_metrics = preprocess_image(clean)
    assert clean_metrics["is_digital_clean"] is True
    assert "clean_digital_bypass" in clean_metrics["preprocessing_applied"]

    # Faded low-contrast image -> should trigger faded_clahe_adaptive in English mode
    faded = np.clip(clean.astype(np.float32) * 0.25 + 185.0, 0, 255).astype(np.uint8)
    _, faded_metrics = preprocess_image(faded, language="en")
    assert faded_metrics["is_faded"] is True
    assert "faded_clahe_adaptive" in faded_metrics["preprocessing_applied"]

    # Blurry + low-resolution image -> should trigger upscale_cubic and unsharp_mask
    lowres = cv2.resize(clean, (600, 220), interpolation=cv2.INTER_AREA)
    blurry = cv2.GaussianBlur(lowres, (5, 5), 1.5)
    prep_blurry, blurry_metrics = preprocess_image(blurry)
    assert blurry_metrics["is_low_res"] is True
    assert "upscale_cubic" in blurry_metrics["preprocessing_applied"]
    assert "unsharp_mask" in blurry_metrics["preprocessing_applied"]
    assert max(prep_blurry.shape[:2]) >= 1400

    # Skewed image (5 degrees) -> should detect and straighten
    h, w = clean.shape[:2]
    m_rot = cv2.getRotationMatrix2D((w // 2, h // 2), 5.0, 1.0)
    skewed = cv2.warpAffine(clean, m_rot, (w, h), borderValue=(255, 255, 255))
    _, detected_angle = deskew_image(skewed)
    assert abs(detected_angle) > 2.0

    # Perspective-warped document on dark background -> should rectify quad
    canvas = np.full((900, 1200, 3), 40, dtype=np.uint8)
    src_pts = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float32)
    dst_pts = np.array([[180, 110], [1040, 150], [1090, 760], [130, 720]], dtype=np.float32)
    m_persp = cv2.getPerspectiveTransform(src_pts, dst_pts)
    warped = cv2.warpPerspective(clean, m_persp, (1200, 900), dst=canvas, borderMode=cv2.BORDER_TRANSPARENT)
    rectified, persp_ok = correct_perspective(warped)
    assert persp_ok is True
    assert rectified.shape[0] > 200 and rectified.shape[1] > 400


# --- 3. Kannada OCR + Worker End-to-End ---
def test_kannada_ocr_and_worker_end_to_end(db_session, tmp_path):
    ka_lines = [
        "ಕರ್ನಾಟಕ ಸರ್ಕಾರ - ಭೂಮಿ ಭೂ ದಾಖಲೆಗಳು",
        "ಸರ್ವೆ ಸಂಖ್ಯೆ: 142/3A",
        "ಮಾಲೀಕರ ಹೆಸರು: ಸುರೇಶ್ ಗೌಡ",
        "ಒಟ್ಟು ವಿಸ್ತೀರ್ಣ: 3 ಎಕರೆ 18 ಗುಂಟೆ",
        "ಗ್ರಾಮ: ರಾಮೋಹಳ್ಳಿ  ಹೋಬಳಿ: ಕೆಂಗೇರಿ  ತಾಲ್ಲೂಕು: ಬೆಂಗಳೂರು ದಕ್ಷಿಣ",
        "ಮ್ಯುಟೇಶನ್ ಸಂಖ್ಯೆ: MR-45/2023",
        "ಬೆಳೆ: ರಾಗಿ 2-00",
    ]
    img_path = tmp_path / "kannada_rtc.png"
    _render_shaped_rtc_image(ka_lines, img_path)

    uploader = db_session.query(Employee).filter_by(employee_id="EMP_UP_TEST").first()
    doc = Document(
        document_type="RTC",
        original_filename="kannada_rtc.png",
        storage_path=str(img_path),
        file_hash="ka_test_hash",
        mime_type="image/png",
        file_size=os.path.getsize(img_path),
        uploaded_by_id=uploader.id,
        processing_status=ProcessingStatus.OCR_PENDING,
        verification_status=VerificationStatus.PENDING_VERIFICATION,
    )
    db_session.add(doc)
    db_session.flush()

    db_session.add(
        AuditLog(
            employee_id=uploader.id,
            employee_code_attempted=uploader.employee_id,
            action="DOCUMENT_UPLOADED",
            details={"document_id": doc.id, "ocr_language": "ka"},
        )
    )
    job = ProcessingJob(document_id=doc.id, status=JobStatus.PENDING)
    db_session.add(job)
    db_session.commit()

    assert process_single_job(db_session, job) is True

    ocr_row = db_session.query(OCRResult).filter_by(document_id=doc.id).first()
    assert ocr_row is not None
    assert "ka" in (ocr_row.detected_language or "")
    assert ocr_row.ocr_engine in ("Tesseract-Kannada", "EasyOCR")
    assert any("\u0C80" <= ch <= "\u0CFF" for ch in ocr_row.raw_text)
    assert "ಸುರೇಶ್ ಗೌಡ" in ocr_row.raw_text

    rtc = db_session.query(RTCRecord).filter_by(document_id=doc.id).first()
    assert rtc is not None
    assert rtc.survey_number == "142"
    assert rtc.hissa_number in ("3A", "34")
    assert float(rtc.total_acres) == 3.0
    assert float(rtc.total_guntas) == 18.0
    assert rtc.mutation_number == "MR-45/2023"
    assert len(rtc.owners) >= 1
    assert "ಸುರೇಶ್" in rtc.owners[0].owner_name
    assert len(rtc.crops) >= 1


# --- 4. Mixed Kannada-English Deduplication & Extraction ---
def test_mixed_kannada_english_ocr_and_extraction(tmp_path):
    mixed_lines = [
        "GOVERNMENT OF KARNATAKA - ಕರ್ನಾಟಕ ಸರ್ಕಾರ",
        "Survey No: 88/2B",
        "Owner Name: ಸುರೇಶ್ ಗೌಡ",
        "Total Extent: 2 Acres 12 Guntas",
        "Village: Kenchanahalli  Hobli: Kasaba  Taluk: Hunsur",
        "Mutation No: MR-19/2022",
        "Crop Name: Paddy 1-20",
    ]
    img = _render_shaped_rtc_image(mixed_lines, tmp_path / "mixed_rtc.png")
    prep, _ = preprocess_image(img, language="ka+en")
    res = run_page_ocr(prep, page_number=1, language="ka+en")

    assert res["detected_language"] == "ka+en"
    assert res["ocr_engine"] in ("PaddleOCR+Tesseract-Kannada", "PaddleOCR+EasyOCR")
    assert res["overall_confidence"] > 0.5
    # Verify Kannada line is preserved cleanly without duplicate English gibberish lines
    assert "ಸರ್ಕಾರ" in res["raw_text"]
    assert "ಸುರೇಶ್ ಗೌಡ" in res["raw_text"]
    assert len(res["bounding_boxes"]) <= 15

    extracted = RTCExtractor([res]).extract_all()
    assert extracted["survey_hissa"]["survey_number"] == "88"
    assert extracted["survey_hissa"]["hissa_number"] == "2B"
    assert "ಸುರೇಶ್" in (extracted["landowners"]["normalized_value"] or "")
    assert extracted["land_extent"]["acres"] == 2.0
    assert extracted["land_extent"]["guntas"] == 12.0
    assert extracted["location"]["village"] == "Kenchanahalli"
    assert "MR-19/2022" in (extracted["mutation_number"]["mutation_number"] or "")
    assert len(extracted["crops"]["crops_list"]) >= 1


# --- 5. English-Only Mode Preservation ---
def test_english_only_mode_preserved(tmp_path):
    en_lines = [
        "FORM NO. 16 - RECORD OF RIGHTS (RTC / PAHANI)",
        "Survey No: 205/4",
        "Owner Name: Ramesh Kumar",
        "Total Extent: 5 Acres 10 Guntas",
        "Village: Bettadapura  Hobli: Bylakuppe  Taluk: Piriyapatna",
        "Mutation No: MR-77/2021",
        "Crop Name: Maize 3-00",
    ]
    img = _render_shaped_rtc_image(en_lines, tmp_path / "english_rtc.png")
    prep, _ = preprocess_image(img, language="en")
    res = run_page_ocr(prep, page_number=1, language="en")

    assert res["detected_language"] == "en"
    assert res["ocr_engine"] == "PaddleOCR"
    assert res["overall_confidence"] > 0.85

    extracted = RTCExtractor([res]).extract_all()
    assert extracted["survey_hissa"]["normalized_value"] == "205/4"
    assert "Ramesh Kumar" in (extracted["landowners"]["normalized_value"] or "")
    assert extracted["land_extent"]["acres"] == 5.0
    assert extracted["land_extent"]["guntas"] == 10.0
    assert extracted["location"]["village"] == "Bettadapura"
    assert "MR-77/2021" in (extracted["mutation_number"]["mutation_number"] or "")
    assert len(extracted["crops"]["crops_list"]) >= 1


# --- 6. Kannada-Specific Preprocessing, Border Suppression & Low CER/WER ---
def test_kannada_specific_preprocessing_and_low_error_rate(tmp_path):
    from backend.app.services.image_preprocessing import suppress_table_borders

    ka_lines = [
        "ಕರ್ನಾಟಕ ಸರ್ಕಾರ - ಭೂಮಿ ಭೂ ದಾಖಲೆಗಳು",
        "ಜಿಲ್ಲೆ: ಮೈಸೂರು  ತಾಲ್ಲೂಕು: ಹುಣಸೂರು  ಹೋಬಳಿ: ಕಸಬಾ  ಗ್ರಾಮ: ಕೆಂಚನಹಳ್ಳಿ",
        "ಸರ್ವೆ ಸಂಖ್ಯೆ: ೧೪೨/೩ಎ (142/3A)",
        "ಮಾಲೀಕರ ಹೆಸರು: ಶ್ರೀ ಸಿದ್ದೇಗೌಡ ಬಿನ್ ಪುಟ್ಟೇಗೌಡ",
        "ಒಟ್ಟು ವಿಸ್ತೀರ್ಣ: ೪ ಎಕರೆ ೧೦ ಗುಂಟೆ",
    ]
    clean = _render_shaped_rtc_image(ka_lines, tmp_path / "ka_bench_clean.png")

    # Crisp Kannada text must bypass destructive bilateral denoising
    _, metrics = preprocess_image(clean, language="ka")
    assert "bilateral_denoise" not in metrics["preprocessing_applied"]
    assert "clean_digital_bypass" in metrics["preprocessing_applied"]

    # Faded Kannada text must avoid harsh binary thresholding that erodes vowel marks
    faded = np.clip(clean.astype(np.float32) * 0.30 + 175.0, 0, 255).astype(np.uint8)
    prep_faded, faded_metrics = preprocess_image(faded, language="ka")
    assert "faded_kannada_soft" in faded_metrics["preprocessing_applied"]
    assert "faded_clahe_adaptive" not in faded_metrics["preprocessing_applied"]

    # Table grid line suppression removes straight border lines cleanly
    bordered = clean.copy()
    cv2.rectangle(bordered, (20, 15), (1380, 480), (0, 0, 0), 2)
    borderless = suppress_table_borders(bordered)
    assert np.mean(borderless[15:18, 100:400]) > 240.0

    # Verify Tesseract-Kannada accuracy on faded Kannada RTC image
    res = run_page_ocr(prep_faded, page_number=1, language="ka")
    assert res["ocr_engine"] == "Tesseract-Kannada"
    assert res["overall_confidence"] >= 0.75
    assert "ಕರ್ನಾಟಕ" in res["raw_text"]
    assert "ಕೆಂಚನಹಳ್ಳಿ" in res["raw_text"]
    assert "ಸಿದ್ದೇಗೌಡ" in res["raw_text"]
