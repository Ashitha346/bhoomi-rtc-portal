import os
from typing import List, Dict, Any, Tuple, Optional
import numpy as np

# Ensure MKLDNN flag is strictly disabled to avoid OneDNN CPU PIR crashes on Windows
os.environ["PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT"] = "False"

# Lazy-loaded PaddleOCR model singletons
_ocr_en = None
_ocr_ka = None

def get_ocr_models():
    """Retrieve or initialize the English and Kannada PaddleOCR instances."""
    global _ocr_en, _ocr_ka
    if _ocr_en is None or _ocr_ka is None:
        from paddleocr import PaddleOCR
        # Initialize English model (PP-OCRv6 without slow UVDoc unwarping and with batching)
        _ocr_en = PaddleOCR(
            lang="en",
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
            text_recognition_batch_size=16,
        )
        # Initialize Kannada model (PP-OCRv3 mobile)
        _ocr_ka = PaddleOCR(
            lang="ka",
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
            text_recognition_batch_size=16,
        )
    return _ocr_en, _ocr_ka

def _parse_paddle_output(raw_res: Any, lang: str) -> List[Dict[str, Any]]:
    """Uniformly normalize output from PaddleOCR 3.x (predict dict) and legacy formats."""
    items = []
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
                if not text or not str(text).strip():
                    continue
                box_coords = box.tolist() if hasattr(box, "tolist") else box
                # Convert 4-point polygon or rectangle to [[x1,y1],[x2,y2],[x3,y3],[x4,y4]]
                items.append({
                    "text": str(text).strip(),
                    "confidence": round(float(score), 4),
                    "bbox": box_coords,
                    "lang": lang,
                })
        elif isinstance(entry, list):
            # Legacy format: [[box, (text, score)], ...]
            for line in entry:
                if len(line) >= 2 and isinstance(line[1], (tuple, list)):
                    box = line[0]
                    text = line[1][0]
                    score = line[1][1]
                    if not text or not str(text).strip():
                        continue
                    items.append({
                        "text": str(text).strip(),
                        "confidence": round(float(score), 4),
                        "bbox": box.tolist() if hasattr(box, "tolist") else box,
                        "lang": lang,
                    })
    return items

def _get_box_top_left(bbox: Any) -> Tuple[float, float]:
    """Helper to extract (y, x) top-left coordinate for reading-order sorting."""
    try:
        if isinstance(bbox, list) and len(bbox) >= 4:
            # [[x1, y1], [x2, y2], [x3, y3], [x4, y4]]
            return float(bbox[0][1]), float(bbox[0][0])
        elif isinstance(bbox, list) and len(bbox) == 4 and not isinstance(bbox[0], list):
            # [x1, y1, x2, y2]
            return float(bbox[1]), float(bbox[0])
    except Exception:
        pass
    return 0.0, 0.0

def run_page_ocr(image: np.ndarray, page_number: int = 1) -> Dict[str, Any]:
    """Execute real PaddleOCR using both 'en' and 'ka' models.
    Preserves raw output of each language model and produces a unified reading-order list.
    """
    ocr_en, ocr_ka = get_ocr_models()

    # 1. Run English model
    res_en = list(ocr_en.predict(image))
    items_en = _parse_paddle_output(res_en, "en")

    # 2. Run Kannada model
    res_ka = list(ocr_ka.predict(image))
    items_ka = _parse_paddle_output(res_ka, "ka")

    # 3. Merge results:
    # Retain all items with their language tags and bounding boxes
    all_items = items_en + items_ka

    # Sort boxes in natural reading order: top-to-bottom (grouped by vertical band), then left-to-right
    # Band height approx 25 pixels
    def sort_key(item):
        y, x = _get_box_top_left(item.get("bbox"))
        band = int(y / 25.0)
        return band, x

    all_items.sort(key=sort_key)

    # Calculate overall average OCR confidence
    confidences = [item["confidence"] for item in all_items if item["confidence"] > 0]
    overall_conf = round(float(np.mean(confidences)), 4) if confidences else 0.0

    # Build raw concatenated text
    raw_lines = [item["text"] for item in all_items]
    raw_text = "\n".join(raw_lines)

    return {
        "page_number": page_number,
        "raw_text": raw_text,
        "overall_confidence": overall_conf,
        "detected_language": "ka+en" if (items_ka and items_en) else ("ka" if items_ka else "en"),
        "raw_en": items_en,
        "raw_ka": items_ka,
        "bounding_boxes": all_items,
    }
