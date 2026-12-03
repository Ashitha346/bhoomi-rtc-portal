import os
import logging
import threading
import unicodedata
from typing import List, Dict, Any, Tuple, Optional
import numpy as np

# Disable OneDNN/MKLDNN on Windows CPU to prevent Paddle PIR crashes
os.environ.setdefault("PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT", "False")

logger = logging.getLogger("bhoomi.ocr")

# Lazy-loaded OCR model singletons and initialization locks
_ocr_en = None
_ocr_ka = None
_en_lock = threading.Lock()
_ka_lock = threading.Lock()


def normalize_ocr_language(language: Optional[str]) -> str:
    """Normalize user-supplied OCR language flag to one of: 'en', 'ka', 'ka+en'."""
    if not language:
        return "ka+en"
    val = language.strip().lower()
    if val in {"en", "eng", "english"}:
        return "en"
    if val in {"ka", "kn", "kan", "kannada"}:
        return "ka"
    if val in {"ka+en", "en+ka", "kn+en", "en+kn", "mixed", "auto", "bilingual"}:
        return "ka+en"
    raise ValueError(f"Unsupported OCR language: {language}")


def _get_en_model():
    """Retrieve or initialize the English PaddleOCR singleton safely."""
    global _ocr_en
    if _ocr_en is None:
        with _en_lock:
            if _ocr_en is None:
                logger.info("Initializing PaddleOCR English model...")
                try:
                    from paddleocr import PaddleOCR

                    _ocr_en = PaddleOCR(
                        lang="en",
                        use_doc_orientation_classify=False,
                        use_doc_unwarping=False,
                        use_textline_orientation=False,
                        text_recognition_batch_size=16,
                        text_det_limit_side_len=1280,
                        text_det_limit_type="max",
                        text_det_thresh=0.25,
                        text_det_box_thresh=0.5,
                        text_det_unclip_ratio=1.6,
                    )
                    logger.info("PaddleOCR English model initialized successfully.")
                except Exception:
                    logger.exception("Failed to initialize PaddleOCR English model.")
                    raise
    return _ocr_en


def _get_ka_model():
    """Retrieve or initialize the Kannada+English EasyOCR singleton safely."""
    global _ocr_ka
    if _ocr_ka is None:
        with _ka_lock:
            if _ocr_ka is None:
                logger.info("Initializing EasyOCR Kannada+English model...")
                try:
                    import easyocr

                    _ocr_ka = easyocr.Reader(["kn", "en"], gpu=False, verbose=False)
                    logger.info("EasyOCR Kannada+English model initialized successfully.")
                except Exception:
                    logger.exception("Failed to initialize EasyOCR Kannada+English model.")
                    raise
    return _ocr_ka


def get_ocr_models():
    """Retrieve or initialize both OCR model instances."""
    return _get_en_model(), _get_ka_model()


def _contains_kannada(text: str) -> bool:
    """Return True if text contains any Kannada Unicode character (U+0C80..U+0CFF)."""
    return any("\u0C80" <= ch <= "\u0CFF" for ch in text)


def _normalize_unicode(text: str) -> str:
    """Normalize recognized Unicode text in NFC form while trimming outer whitespace."""
    return unicodedata.normalize("NFC", str(text).strip())


def _parse_paddle_output(raw_res: Any, lang: str) -> List[Dict[str, Any]]:
    """Uniformly normalize output from PaddleOCR 3.x (predict dict) and legacy formats."""
    items: List[Dict[str, Any]] = []
    if not raw_res:
        return items

    result_list = list(raw_res) if not isinstance(raw_res, list) else raw_res

    for entry in result_list:
        if isinstance(entry, dict):
            texts = entry.get("rec_texts", [])
            scores = entry.get("rec_scores", [])
            boxes = entry.get("rec_boxes", [])
            if (boxes is None or len(boxes) == 0) and "rec_polys" in entry:
                boxes = entry.get("rec_polys", [])

            for text, score, box in zip(texts, scores, boxes):
                cleaned = _normalize_unicode(text) if text else ""
                if not cleaned:
                    continue
                box_coords = box.tolist() if hasattr(box, "tolist") else box
                items.append(
                    {
                        "text": cleaned,
                        "confidence": round(float(score), 4),
                        "bbox": box_coords,
                        "lang": lang,
                        "engine": "PaddleOCR",
                    }
                )
        elif isinstance(entry, list):
            for line in entry:
                if len(line) >= 2 and isinstance(line[1], (tuple, list)):
                    box = line[0]
                    text = line[1][0]
                    score = line[1][1]
                    cleaned = _normalize_unicode(text) if text else ""
                    if not cleaned:
                        continue
                    items.append(
                        {
                            "text": cleaned,
                            "confidence": round(float(score), 4),
                            "bbox": box.tolist() if hasattr(box, "tolist") else box,
                            "lang": lang,
                            "engine": "PaddleOCR",
                        }
                    )
    return items


def _parse_easyocr_output(raw_res: Any) -> List[Dict[str, Any]]:
    """Normalize EasyOCR [(bbox, text, conf), ...] output into standard token dicts."""
    items: List[Dict[str, Any]] = []
    if not raw_res:
        return items

    for entry in raw_res:
        if len(entry) < 3:
            continue
        box, text, score = entry[0], entry[1], entry[2]
        cleaned = _normalize_unicode(text) if text else ""
        if not cleaned:
            continue
        poly = [[int(round(pt[0])), int(round(pt[1]))] for pt in box]
        token_lang = "ka" if _contains_kannada(cleaned) else "en"
        items.append(
            {
                "text": cleaned,
                "confidence": round(float(score), 4),
                "bbox": poly,
                "lang": token_lang,
                "engine": "EasyOCR",
            }
        )
    return items


def _bbox_to_rect(bbox: Any) -> Tuple[float, float, float, float]:
    """Convert polygon or 4-element bbox into (x1, y1, x2, y2)."""
    try:
        if isinstance(bbox, list) and len(bbox) >= 4 and isinstance(bbox[0], list):
            xs = [float(pt[0]) for pt in bbox]
            ys = [float(pt[1]) for pt in bbox]
            return min(xs), min(ys), max(xs), max(ys)
        if isinstance(bbox, list) and len(bbox) == 4:
            return float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
    except Exception:
        pass
    return 0.0, 0.0, 0.0, 0.0


def _overlap_ratio(rect_a: Tuple[float, float, float, float], rect_b: Tuple[float, float, float, float]) -> float:
    """Compute intersection over the smaller box area, plus strong row+horizontal overlap check."""
    ax1, ay1, ax2, ay2 = rect_a
    bx1, by1, bx2, by2 = rect_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter = (ix2 - ix1) * (iy2 - iy1)
    area_a = max((ax2 - ax1) * (ay2 - ay1), 1.0)
    area_b = max((bx2 - bx1) * (by2 - by1), 1.0)
    return inter / min(area_a, area_b)


def _fuse_mixed_results(
    items_en: List[Dict[str, Any]],
    items_ka: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Merge English PaddleOCR and Kannada+English EasyOCR tokens with two-pass script-aware IoU deduplication.

    Pass 1: Process all EasyOCR tokens containing Kannada Unicode first, suppressing any
    overlapping PaddleOCR English boxes (so wide English boxes spanning Kannada text are
    discarded before pure-English matching).
    Pass 2: Process remaining non-Kannada EasyOCR tokens against remaining English tokens,
    keeping whichever is higher confidence (slightly favoring PaddleOCR for crisp Latin/digits).
    """
    fused: List[Dict[str, Any]] = []
    used_en = set()
    used_ka = set()

    # Pass 1: Kannada-script tokens take unconditional precedence over overlapping English boxes
    for k_idx, ka_item in enumerate(items_ka):
        if not _contains_kannada(ka_item["text"]):
            continue
        ka_rect = _bbox_to_rect(ka_item.get("bbox"))
        for e_idx, en_item in enumerate(items_en):
            if _overlap_ratio(ka_rect, _bbox_to_rect(en_item.get("bbox"))) >= 0.30:
                used_en.add(e_idx)
        fused.append(ka_item)
        used_ka.add(k_idx)

    # Pass 2: Remaining non-Kannada tokens from EasyOCR vs unsuppressed PaddleOCR English tokens
    for k_idx, ka_item in enumerate(items_ka):
        if k_idx in used_ka:
            continue
        ka_rect = _bbox_to_rect(ka_item.get("bbox"))
        overlapping_en_indices = [
            e_idx for e_idx, en_item in enumerate(items_en)
            if e_idx not in used_en and _overlap_ratio(ka_rect, _bbox_to_rect(en_item.get("bbox"))) >= 0.35
        ]
        if not overlapping_en_indices:
            fused.append(ka_item)
            continue

        matched_en = [items_en[i] for i in overlapping_en_indices]
        avg_en_conf = float(np.mean([e["confidence"] for e in matched_en]))
        used_en.update(overlapping_en_indices)
        if avg_en_conf + 0.05 >= ka_item["confidence"]:
            fused.extend(matched_en)
        else:
            fused.append(ka_item)

    for e_idx, en_item in enumerate(items_en):
        if e_idx not in used_en:
            fused.append(en_item)

    return fused


def _run_english_ocr(image: np.ndarray) -> List[Dict[str, Any]]:
    """Execute PaddleOCR English recognition."""
    ocr_en = _get_en_model()
    res_en = list(ocr_en.predict(image))
    return _parse_paddle_output(res_en, "en")


def _run_kannada_ocr(image: np.ndarray) -> List[Dict[str, Any]]:
    """Execute EasyOCR Kannada+English recognition tuned for small and faded glyphs."""
    ocr_ka = _get_ka_model()
    h, w = image.shape[:2]
    mag_ratio = 1.35 if max(h, w) < 1600 else 1.0
    raw_ka = ocr_ka.readtext(
        image,
        mag_ratio=mag_ratio,
        add_margin=0.14,
        width_ths=0.85,
        text_threshold=0.68,
        low_text=0.38,
        link_threshold=0.40,
        paragraph=False,
    )
    return _parse_easyocr_output(raw_ka)


def _sort_reading_order(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Sort bounding boxes top-to-bottom in vertical line bands (by vertical center), then left-to-right."""
    if not items:
        return items
    heights = []
    for item in items:
        _, y1, _, y2 = _bbox_to_rect(item.get("bbox"))
        if y2 > y1:
            heights.append(y2 - y1)
    median_h = float(np.median(heights)) if heights else 25.0
    band_h = max(18.0, median_h * 0.85)

    def sort_key(item: Dict[str, Any]) -> Tuple[int, float]:
        x1, y1, _, y2 = _bbox_to_rect(item.get("bbox"))
        y_mid = (y1 + y2) / 2.0
        return int(y_mid / band_h), x1

    return sorted(items, key=sort_key)


def run_page_ocr(
    image: np.ndarray,
    page_number: int = 1,
    language: Optional[str] = "ka+en",
) -> Dict[str, Any]:
    """Execute OCR on a single preprocessed page for the requested language mode ('en', 'ka', or 'ka+en').

    Preserves raw engine outputs ('raw_en', 'raw_ka'), computes genuine average OCR
    confidence, and returns reading-order sorted Unicode tokens with bounding boxes.
    """
    lang_mode = normalize_ocr_language(language)

    items_en: List[Dict[str, Any]] = []
    items_ka: List[Dict[str, Any]] = []

    if lang_mode == "en":
        items_en = _run_english_ocr(image)
        all_items = list(items_en)
        ocr_engine = "PaddleOCR"
    elif lang_mode == "ka":
        items_ka = _run_kannada_ocr(image)
        all_items = list(items_ka)
        ocr_engine = "EasyOCR"
    else:
        items_en = _run_english_ocr(image)
        items_ka = _run_kannada_ocr(image)
        all_items = _fuse_mixed_results(items_en, items_ka)
        ocr_engine = "PaddleOCR+EasyOCR"

    all_items = _sort_reading_order(all_items)

    confidences = [item["confidence"] for item in all_items if item["confidence"] > 0]
    overall_conf = round(float(np.mean(confidences)), 4) if confidences else 0.0

    raw_lines = [item["text"] for item in all_items]
    raw_text = "\n".join(raw_lines)

    has_ka = any(_contains_kannada(item["text"]) for item in all_items)
    has_en = any(
        any("a" <= ch.lower() <= "z" for ch in item["text"])
        for item in all_items
    )
    if has_ka and has_en:
        detected_lang = "ka+en"
    elif has_ka:
        detected_lang = "ka"
    else:
        detected_lang = "en"

    return {
        "page_number": page_number,
        "raw_text": raw_text,
        "overall_confidence": overall_conf,
        "detected_language": detected_lang,
        "requested_language": lang_mode,
        "ocr_engine": ocr_engine,
        "raw_en": items_en,
        "raw_ka": items_ka,
        "bounding_boxes": all_items,
    }
