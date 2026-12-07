import re
from typing import Dict, Any, Tuple
import cv2
import numpy as np

UPLOAD_DOCUMENT_TYPES = [
    {
        "id": "RTC",
        "label_en": "RTC / Pahani",
        "label_ka": "ಆರ್‌ಟಿಸಿ / ಪಹಣಿ",
    },
    {
        "id": "CADASTRAL_MAP",
        "label_en": "Cadastral map",
        "label_ka": "ಕ್ಯಾಡಾಸ್ಟ್ರಲ್ ನಕ್ಷೆ",
    },
    {
        "id": "AGREEMENT_OF_SALE",
        "label_en": "Agreement of sale",
        "label_ka": "ಮಾರಾಟದ ಒಪ್ಪಂದ",
    },
]

SUPPORTED_DOCUMENT_TYPES = {item["id"] for item in UPLOAD_DOCUMENT_TYPES} | {"AUTO"}


def normalize_document_type(doc_type: str | None) -> str:
    """Normalize upload document_type flag into 'RTC', 'CADASTRAL_MAP', 'AGREEMENT_OF_SALE', or 'AUTO'."""
    if not doc_type:
        return "RTC"
    val = doc_type.strip().upper().replace("-", "_").replace(" ", "_")
    if val in {"RTC", "PAHANI", "FORM16", "FORM_16"}:
        return "RTC"
    if val in {"CADASTRAL_MAP", "CADASTRAL", "MAP", "VILLAGE_MAP", "FMB", "TIPPAN", "SURVEY_MAP"}:
        return "CADASTRAL_MAP"
    if val in {
        "AGREEMENT_OF_SALE",
        "AGREEMENT_FOR_SALE",
        "SALE_AGREEMENT",
        "AGREEMENT",
        "E_STAMP",
        "ESTAMP",
    }:
        return "AGREEMENT_OF_SALE"
    if val in {"AUTO", "AUTO_DETECT", "DETECT"}:
        return "AUTO"
    raise ValueError(f"Unsupported document type: {doc_type}")


_RTC_KEYWORDS = (
    "record of rights",
    "tenancy and crops",
    "form no. 16",
    "form 16",
    "pahani",
    "khatedar",
    "cultivator",
    "mutation",
    "surnoc",
    "land revenue",
    "ಹಕ್ಕುಗಳ ದಾಖಲೆ",
    "ಪಹಣಿ",
    "ಖಾತೆದಾರ",
    "ಸಾಗುವಳಿದಾರ",
    "ಮ್ಯುಟೇಶನ್",
    "ಭೂ ಕಂದಾಯ",
    "ಸುರ್ನೋಕ್",
)

_MAP_KEYWORDS = (
    "cadastral",
    "village map",
    "survey map",
    "survey sketch",
    "fmb",
    "field measurement",
    "tippan",
    "scale",
    "north",
    "cart track",
    "footpath",
    "pathway",
    "water body",
    "nala",
    "canal",
    "tank",
    "bund",
    "ಗ್ರಾಮ ನಕ್ಷೆ",
    "ನಕ್ಷೆ",
    "ಉತ್ತರ",
    "ಪ್ರಮಾಣ",
    "ಸ್ಕೇಲ್",
    "ರಸ್ತೆ",
    "ಕಾಲುದಾರಿ",
    "ಕೆರೆ",
    "ಹಳ್ಳ",
    "ಕಾಲುವೆ",
)

_AGREEMENT_KEYWORDS = (
    "india non judicial",
    "e-stamp",
    "estamp",
    "certificate no",
    "certificate issued date",
    "in-ka",
    "agreement of sale",
    "agreement for sale",
    "sale agreement",
    "stamp duty paid by",
    "stamp duty amount",
    "consideration price",
    "total sale consideration",
    "first party",
    "second party",
    "hereinafter called the vendor",
    "hereinafter called the seller",
    "hereinafter called the purchaser",
    "hereinafter called the buyer",
    "schedule of property",
    "ಕ್ರಯದ ಕರಾರು",
    "ಮಾರಾಟದ ಒಪ್ಪಂದ",
    "ಮಾರಾಟ ಒಪ್ಪಂದ",
    "ಇ-ಸ್ಟಾಂಪ್",
    "ಪ್ರಮಾಣಪತ್ರ ಸಂಖ್ಯೆ",
    "ಮುದ್ರಾಂಕ ಶುಲ್ಕ",
    "ಮಾರಾಟಗಾರ",
    "ಖರೀದಿದಾರ",
)


def _extract_visual_layout_features(image: np.ndarray) -> Dict[str, Any]:
    """Measure structural line and polygon features distinguishing tabular RTCs from graphical maps."""
    if image is None or image.size == 0:
        return {"axis_line_ratio": 0.0, "diagonal_edge_ratio": 0.0, "polygon_count": 0}

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape[:2]
    scale = min(1.0, 1200.0 / max(h, w))
    if scale < 1.0:
        gray = cv2.resize(gray, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    sh, sw = gray.shape[:2]

    _, bw = cv2.threshold(255 - gray, 40, 255, cv2.THRESH_BINARY)
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(30, sw // 10), 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(30, sh // 10)))
    h_lines = cv2.morphologyEx(bw, cv2.MORPH_OPEN, h_kernel)
    v_lines = cv2.morphologyEx(bw, cv2.MORPH_OPEN, v_kernel)
    axis_pixels = float(np.count_nonzero(h_lines) + np.count_nonzero(v_lines))
    total_ink = float(max(1, np.count_nonzero(bw)))
    axis_line_ratio = axis_pixels / total_ink

    # Measure non-axis-aligned boundary edges via Sobel gradient orientation
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.hypot(gx, gy)
    strong = mag > 45.0
    if np.any(strong):
        ang = np.abs(np.degrees(np.arctan2(gy[strong], gx[strong])))
        ang = ang % 90.0
        diagonal = (ang > 12.0) & (ang < 78.0)
        diagonal_edge_ratio = float(np.mean(diagonal))
    else:
        diagonal_edge_ratio = 0.0

    # Count non-rectangular closed parcel-like polygons
    closed = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=1)
    contours, _ = cv2.findContours(closed, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    page_area = float(sh * sw)
    poly_count = 0
    non_rect_polys = 0
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < 0.008 * page_area or area > 0.75 * page_area:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.015 * peri, True)
        if len(approx) >= 3:
            poly_count += 1
            if len(approx) != 4:
                non_rect_polys += 1

    return {
        "axis_line_ratio": round(axis_line_ratio, 4),
        "diagonal_edge_ratio": round(diagonal_edge_ratio, 4),
        "polygon_count": poly_count,
        "non_rect_polygons": non_rect_polys,
    }


def classify_document_type(
    filename: str = "",
    ocr_text: str = "",
    image: np.ndarray | None = None,
) -> Tuple[str, float, Dict[str, Any]]:
    """Classify an uploaded land-record document as 'RTC', 'CADASTRAL_MAP', or 'AGREEMENT_OF_SALE'."""
    txt_low = (ocr_text or "").lower()
    fname_low = (filename or "").lower()

    rtc_hits = sum(1 for kw in _RTC_KEYWORDS if kw in txt_low)
    map_hits = sum(1 for kw in _MAP_KEYWORDS if kw in txt_low)
    agreement_hits = sum(1 for kw in _AGREEMENT_KEYWORDS if kw in txt_low)

    if any(k in fname_low for k in ("agreement", "sale_deed", "sale_agreement", "estamp", "kararu")):
        agreement_hits += 2
    elif any(k in fname_low for k in ("cadastral", "fmb", "village_map", "tippan", "survey_map")):
        map_hits += 1
    elif any(k in fname_low for k in ("rtc", "pahani", "form16")):
        rtc_hits += 1

    visual = _extract_visual_layout_features(image) if image is not None else {}
    diag_ratio = visual.get("diagonal_edge_ratio", 0.0)
    non_rect = visual.get("non_rect_polygons", 0)
    axis_ratio = visual.get("axis_line_ratio", 0.0)

    map_score = map_hits * 2.0
    rtc_score = rtc_hits * 2.0
    agreement_score = agreement_hits * 2.2
    if re.search(r"IN-KA[0-9A-Z\-]{6,}", ocr_text or "", flags=re.IGNORECASE):
        agreement_score += 3.5

    if diag_ratio >= 0.22:
        map_score += 2.2
    if non_rect >= 2:
        map_score += 2.0
    if axis_ratio >= 0.28 and non_rect <= 1 and agreement_score < 3.0:
        rtc_score += 2.0
    if len(re.findall(r"\d+\.\d{2}\.\d{2}", ocr_text or "")) >= 3:
        rtc_score += 1.5

    scores = {"AGREEMENT_OF_SALE": agreement_score, "CADASTRAL_MAP": map_score, "RTC": rtc_score}
    if agreement_score > map_score and agreement_score > rtc_score:
        runner_up = max(map_score, rtc_score)
        conf = min(0.98, 0.58 + 0.08 * (agreement_score - runner_up))
        doc_type = "AGREEMENT_OF_SALE"
    elif map_score > rtc_score:
        conf = min(0.98, 0.55 + 0.1 * (map_score - max(rtc_score, agreement_score)))
        doc_type = "CADASTRAL_MAP"
    else:
        conf = min(0.98, 0.55 + 0.1 * max(0.5, rtc_score - max(map_score, agreement_score)))
        doc_type = "RTC"

    evidence = {
        "rtc_keyword_hits": rtc_hits,
        "map_keyword_hits": map_hits,
        "agreement_keyword_hits": agreement_hits,
        "visual": visual,
        "rtc_score": round(rtc_score, 2),
        "map_score": round(map_score, 2),
        "agreement_score": round(agreement_score, 2),
        "scores": {k: round(v, 2) for k, v in scores.items()},
    }
    return doc_type, round(conf, 4), evidence
