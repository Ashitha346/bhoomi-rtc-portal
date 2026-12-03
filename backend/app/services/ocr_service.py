import os
import re
import logging
import threading
import unicodedata
import urllib.request
from typing import List, Dict, Any, Tuple, Optional

import cv2
import numpy as np
from PIL import Image

from backend.app.services.image_preprocessing import suppress_table_borders

# Disable OneDNN/MKLDNN on Windows CPU to prevent Paddle PIR crashes
os.environ.setdefault("PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT", "False")

logger = logging.getLogger("bhoomi.ocr")

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
_TESSDATA_DIR = os.path.join(_PROJECT_ROOT, "backend", "storage", "tessdata")
_TESSDATA_URLS = {
    "kan.traineddata": "https://github.com/tesseract-ocr/tessdata_best/raw/main/kan.traineddata",
    "eng.traineddata": "https://github.com/tesseract-ocr/tessdata_best/raw/main/eng.traineddata",
    "Kannada.traineddata": "https://github.com/tesseract-ocr/tessdata_best/raw/main/script/Kannada.traineddata",
}

# Lazy-loaded OCR model singletons and initialization locks
_ocr_en = None
_ocr_ka = None
_det_ka = None
_tessdata_ready = False
_en_lock = threading.Lock()
_ka_lock = threading.Lock()
_det_lock = threading.Lock()
_tess_lock = threading.Lock()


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


def _get_ka_det_model():
    """Retrieve or initialize the fast high-resolution PaddleOCR text detector for Kannada regions."""
    global _det_ka
    if _det_ka is None:
        with _det_lock:
            if _det_ka is None:
                logger.info("Initializing PaddleOCR Kannada text detector (PP-OCRv4_mobile_det)...")
                try:
                    from paddleocr import TextDetection

                    _det_ka = TextDetection(
                        model_name="PP-OCRv4_mobile_det",
                        limit_side_len=2400,
                        limit_type="max",
                        thresh=0.22,
                        box_thresh=0.45,
                        unclip_ratio=1.45,
                    )
                    logger.info("PaddleOCR Kannada text detector initialized successfully.")
                except Exception:
                    logger.exception("Failed to initialize PaddleOCR Kannada text detector.")
                    raise
    return _det_ka


def _ensure_tessdata() -> str:
    """Ensure official tessdata_best Kannada & English LSTM models exist locally and return directory path."""
    global _tessdata_ready
    if _tessdata_ready:
        return _TESSDATA_DIR
    with _tess_lock:
        if not _tessdata_ready:
            os.makedirs(_TESSDATA_DIR, exist_ok=True)
            for fname, url in _TESSDATA_URLS.items():
                dst = os.path.join(_TESSDATA_DIR, fname)
                if not os.path.exists(dst) or os.path.getsize(dst) < 100_000:
                    logger.info("Downloading Tesseract tessdata_best model: %s", fname)
                    urllib.request.urlretrieve(url, dst)
            _tessdata_ready = True
    return _TESSDATA_DIR


def _get_ka_model():
    """Retrieve or initialize the EasyOCR fallback singleton safely."""
    global _ocr_ka
    if _ocr_ka is None:
        with _ka_lock:
            if _ocr_ka is None:
                logger.info("Initializing EasyOCR Kannada+English fallback model...")
                try:
                    import easyocr

                    _ocr_ka = easyocr.Reader(["kn", "en"], gpu=False, verbose=False)
                    logger.info("EasyOCR Kannada+English fallback model initialized successfully.")
                except Exception:
                    logger.exception("Failed to initialize EasyOCR Kannada+English fallback model.")
                    raise
    return _ocr_ka


def get_ocr_models():
    """Retrieve or initialize the primary English PaddleOCR model and Kannada detector."""
    return _get_en_model(), _get_ka_det_model()


def _contains_kannada(text: str) -> bool:
    """Return True if text contains any character in the Kannada Unicode block (U+0C80..U+0CFF)."""
    return any("\u0C80" <= ch <= "\u0CFF" for ch in text)


def _has_kannada_letter(text: str) -> bool:
    """Return True if text contains at least one Kannada vowel or consonant letter (excludes bare numerals)."""
    return any("\u0C85" <= ch <= "\u0CB9" or ch in ("\u0CE0", "\u0CE1") for ch in text)


def _normalize_unicode(text: str) -> str:
    """Normalize recognized Unicode text in NFC form while trimming outer whitespace."""
    return unicodedata.normalize("NFC", str(text).strip())


def _postprocess_kannada_text(text: str) -> str:
    """Clean common Kannada OCR artifacts (ZWNJ/ZWJ, Anusvara vs digit-zero, stray border pipes)."""
    if not text:
        return ""
    cleaned = _normalize_unicode(text)
    cleaned = cleaned.replace("\u200c", "").replace("\u200d", "")
    # Anusvara (ಂ) immediately after a Kannada vowel/consonant is sometimes decoded as Kannada zero (೦)
    cleaned = re.sub(r"(?<=[\u0C85-\u0CB9\u0CBE-\u0CCC\u0CE0\u0CE1])\u0CE6", "\u0C82", cleaned)
    cleaned = re.sub(r"^[\|\[\]]+\s*", "", cleaned)
    cleaned = re.sub(r"\s*[\|\[\]]+$", "", cleaned)
    return cleaned.strip()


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
    """Compute intersection over the smaller box area."""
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
    """Merge English PaddleOCR and Kannada tokens with two-pass script-aware IoU deduplication."""
    fused: List[Dict[str, Any]] = []
    used_en = set()
    used_ka = set()

    # Pass 1: Kannada-script tokens take precedence over overlapping English boxes
    for k_idx, ka_item in enumerate(items_ka):
        if not _contains_kannada(ka_item["text"]):
            continue
        ka_rect = _bbox_to_rect(ka_item.get("bbox"))
        for e_idx, en_item in enumerate(items_en):
            if _overlap_ratio(ka_rect, _bbox_to_rect(en_item.get("bbox"))) >= 0.30:
                used_en.add(e_idx)
        fused.append(ka_item)
        used_ka.add(k_idx)

    # Pass 2: Remaining non-Kannada tokens vs unsuppressed PaddleOCR English tokens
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


def _merge_split_horizontal_boxes(polys: Any, max_gap: int = 10) -> List[List[float]]:
    """Merge horizontally adjacent/overlapping sub-word polygons on the same text row (fixes split Kannada conjunct words)."""
    rects: List[List[float]] = []
    for p in polys:
        xs = [float(pt[0]) for pt in p]
        ys = [float(pt[1]) for pt in p]
        rects.append([min(xs), min(ys), max(xs), max(ys)])
    rects.sort(key=lambda r: (r[1], r[0]))

    merged: List[List[float]] = []
    for r in rects:
        matched = False
        for m in merged:
            inter_y = max(0.0, min(m[3], r[3]) - max(m[1], r[1]))
            min_h = max(1.0, min(m[3] - m[1], r[3] - r[1]))
            if inter_y / min_h >= 0.55 and max(r[0] - m[2], m[0] - r[2]) <= max_gap:
                m[0] = min(m[0], r[0])
                m[1] = min(m[1], r[1])
                m[2] = max(m[2], r[2])
                m[3] = max(m[3], r[3])
                matched = True
                break
        if not matched:
            merged.append(r)
    return merged


def _prepare_line_crop(crop: np.ndarray, target_h: int = 64, pad_y: int = 14, pad_x: int = 20) -> Tuple[Image.Image, np.ndarray, float]:
    """Upscale tiny text crops cleanly with cubic interpolation and add white padding for LSTM decoding."""
    scale = 1.0
    if crop.shape[0] < target_h:
        scale = float(target_h) / float(crop.shape[0])
        crop_up = cv2.resize(
            crop,
            (max(4, int(round(crop.shape[1] * scale))), target_h),
            interpolation=cv2.INTER_CUBIC,
        )
    else:
        crop_up = crop
    padded = cv2.copyMakeBorder(
        crop_up, pad_y, pad_y, pad_x, pad_x, cv2.BORDER_CONSTANT, value=(255, 255, 255)
    )
    pil_crop = Image.fromarray(cv2.cvtColor(padded, cv2.COLOR_BGR2RGB))
    return pil_crop, padded, scale


def _run_english_ocr(image: np.ndarray) -> List[Dict[str, Any]]:
    """Execute PaddleOCR English recognition."""
    ocr_en = _get_en_model()
    res_en = list(ocr_en.predict(image))
    return _parse_paddle_output(res_en, "en")


def _run_kannada_easyocr_fallback(image: np.ndarray) -> List[Dict[str, Any]]:
    """Fallback Kannada+English EasyOCR execution if Tesseract resources are unavailable."""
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


def _run_kannada_ocr(image: np.ndarray) -> Tuple[List[Dict[str, Any]], str]:
    """Execute high-accuracy Kannada recognition combining PaddleOCR detection with Tesseract 5 tessdata_best."""
    try:
        from tesserocr import PyTessBaseAPI, PSM

        tess_dir = _ensure_tessdata()
        det = _get_ka_det_model()
        clean_img = suppress_table_borders(image)
        ch, cw = clean_img.shape[:2]
        det_res = list(det.predict(clean_img))
        polys = det_res[0].get("dt_polys", []) if det_res else []
        rects = _merge_split_horizontal_boxes(polys, max_gap=10)

        items: List[Dict[str, Any]] = []
        with PyTessBaseAPI(path=tess_dir, lang="Kannada", psm=PSM.SINGLE_LINE) as api:
            for x1f, y1f, x2f, y2f in rects:
                x1 = max(0, int(x1f) - 5)
                y1 = max(0, int(y1f) - 4)
                x2 = min(cw, int(x2f) + 5)
                y2 = min(ch, int(y2f) + 4)
                crop = clean_img[y1:y2, x1:x2]
                if crop.size == 0 or crop.shape[0] < 6 or crop.shape[1] < 6:
                    continue

                pil_crop, _, _ = _prepare_line_crop(crop)
                api.SetImage(pil_crop)
                raw_txt = api.GetUTF8Text()
                conf = float(api.MeanTextConf()) / 100.0
                cleaned = _postprocess_kannada_text(raw_txt)
                if not cleaned:
                    continue

                items.append(
                    {
                        "text": cleaned,
                        "confidence": round(conf, 4),
                        "bbox": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
                        "lang": "ka" if _contains_kannada(cleaned) else "en",
                        "engine": "Tesseract-Kannada",
                    }
                )
        return items, "Tesseract-Kannada"
    except Exception:
        logger.exception("Tesseract-Kannada execution failed; falling back to EasyOCR.")
        return _run_kannada_easyocr_fallback(image), "EasyOCR"


def _run_mixed_ocr(image: np.ndarray) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """Execute script-separated mixed OCR: Tesseract for Kannada spans and single-pass PaddleOCR for English spans."""
    try:
        from tesserocr import PyTessBaseAPI, PSM, RIL

        tess_dir = _ensure_tessdata()
        det = _get_ka_det_model()
        clean_img = suppress_table_borders(image)
        ch, cw = clean_img.shape[:2]
        det_res = list(det.predict(clean_img))
        polys = det_res[0].get("dt_polys", []) if det_res else []
        rects = _merge_split_horizontal_boxes(polys, max_gap=10)

        ka_tokens: List[Dict[str, Any]] = []
        en_masked_img = image.copy()

        pad_y, pad_x = 14, 20
        with (
            PyTessBaseAPI(path=tess_dir, lang="Kannada", psm=PSM.SINGLE_LINE) as api_script,
            PyTessBaseAPI(path=tess_dir, lang="kan", psm=PSM.SINGLE_LINE) as api_kan,
            PyTessBaseAPI(path=tess_dir, lang="eng", psm=PSM.SINGLE_LINE) as api_eng,
        ):
            for x1f, y1f, x2f, y2f in rects:
                x1 = max(0, int(x1f) - 5)
                y1 = max(0, int(y1f) - 4)
                x2 = min(cw, int(x2f) + 5)
                y2 = min(ch, int(y2f) + 4)
                crop = clean_img[y1:y2, x1:x2]
                if crop.size == 0 or crop.shape[0] < 6 or crop.shape[1] < 6:
                    continue

                pil_crop, crop_padded, scale = _prepare_line_crop(crop, target_h=64, pad_y=pad_y, pad_x=pad_x)
                api_script.SetImage(pil_crop)
                txt_script = _postprocess_kannada_text(api_script.GetUTF8Text())
                conf_script = float(api_script.MeanTextConf()) / 100.0

                has_ka_letters = _has_kannada_letter(txt_script)
                has_en_words = bool(re.search(r"[A-Za-z]{2,}", txt_script))

                # Pure Kannada line/cell -> preserve crisp full line token directly and mask it from English image
                if has_ka_letters and not has_en_words:
                    ka_tokens.append(
                        {
                            "text": txt_script,
                            "confidence": round(conf_script, 4),
                            "bbox": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
                            "lang": "ka",
                            "engine": "Tesseract-Kannada",
                        }
                    )
                    cv2.rectangle(
                        en_masked_img,
                        (max(0, x1 - 2), max(0, y1 - 2)),
                        (min(cw, x2 + 2), min(ch, y2 + 2)),
                        (255, 255, 255),
                        -1,
                    )
                    continue

                # Bilingual or potentially mixed box: isolate verified Kannada words via Tesseract word iterator
                api_kan.SetImage(pil_crop)
                api_kan.Recognize()
                ri = api_kan.GetIterator()
                word_spans: List[Tuple[str, float, List[int]]] = []
                if ri:
                    while True:
                        word_txt = ""
                        try:
                            if not ri.Empty(RIL.WORD):
                                word_txt = ri.GetUTF8Text(RIL.WORD)
                        except RuntimeError:
                            word_txt = ""
                        w_conf = float(ri.Confidence(RIL.WORD)) / 100.0
                        wb = ri.BoundingBox(RIL.WORD)
                        if word_txt and wb:
                            wt = _postprocess_kannada_text(word_txt)
                            if wt and _has_kannada_letter(wt):
                                is_real_ka = w_conf >= 0.80
                                if not is_real_ka:
                                    sx1 = max(0, wb[0] - 6)
                                    sy1 = max(0, wb[1] - 4)
                                    sx2 = min(crop_padded.shape[1], wb[2] + 6)
                                    sy2 = min(crop_padded.shape[0], wb[3] + 4)
                                    api_eng.SetImage(
                                        Image.fromarray(cv2.cvtColor(crop_padded[sy1:sy2, sx1:sx2], cv2.COLOR_BGR2RGB))
                                    )
                                    we = ""
                                    try:
                                        we = api_eng.GetUTF8Text().strip()
                                    except RuntimeError:
                                        we = ""
                                    ce = float(api_eng.MeanTextConf()) / 100.0
                                    if not (re.fullmatch(r"[A-Za-z0-9\-/.,:()]+", we or "") and ce >= max(0.72, w_conf + 0.02)):
                                        is_real_ka = True

                                if is_real_ka:
                                    bx1 = max(0, int(round(x1 + (wb[0] - pad_x) / scale)))
                                    by1 = max(0, int(round(y1 + (wb[1] - pad_y) / scale)))
                                    bx2 = min(cw, int(round(x1 + (wb[2] - pad_x) / scale)))
                                    by2 = min(ch, int(round(y1 + (wb[3] - pad_y) / scale)))
                                    word_spans.append((wt, w_conf, [bx1, by1, bx2, by2]))
                                    cv2.rectangle(
                                        en_masked_img,
                                        (max(0, bx1 - 2), max(0, by1 - 2)),
                                        (min(cw, bx2 + 2), min(ch, by2 + 2)),
                                        (255, 255, 255),
                                        -1,
                                    )
                        if not ri.Next(RIL.WORD):
                            break

                # Merge contiguous Kannada words on the line into cohesive phrase tokens
                if word_spans:
                    phrases = []
                    cur_t, cur_c, cur_b = [word_spans[0][0]], [word_spans[0][1]], list(word_spans[0][2])
                    line_h = max(10, y2 - y1)
                    for wt, wc, bb in word_spans[1:]:
                        if bb[0] - cur_b[2] <= max(20, int(line_h * 1.1)):
                            cur_t.append(wt)
                            cur_c.append(wc)
                            cur_b[0] = min(cur_b[0], bb[0])
                            cur_b[1] = min(cur_b[1], bb[1])
                            cur_b[2] = max(cur_b[2], bb[2])
                            cur_b[3] = max(cur_b[3], bb[3])
                        else:
                            phrases.append((" ".join(cur_t), float(np.mean(cur_c)), cur_b))
                            cur_t, cur_c, cur_b = [wt], [wc], list(bb)
                    phrases.append((" ".join(cur_t), float(np.mean(cur_c)), cur_b))

                    for pt, pc, pb in phrases:
                        bx1, by1, bx2, by2 = pb
                        ka_tokens.append(
                            {
                                "text": pt,
                                "confidence": round(pc, 4),
                                "bbox": [[bx1, by1], [bx2, by1], [bx2, by2], [bx1, by2]],
                                "lang": "ka",
                                "engine": "Tesseract-Kannada",
                            }
                        )

        # Single-pass English recognition on the Kannada-masked page
        items_en = _run_english_ocr(en_masked_img)
        clean_en = [
            e
            for e in items_en
            if e["confidence"] >= 0.55 and re.search(r"[A-Za-z0-9]", e["text"])
        ]
        # Suppress any English token overlapping a Kannada phrase
        final_en = []
        for en_item in clean_en:
            en_rect = _bbox_to_rect(en_item.get("bbox"))
            if not any(_overlap_ratio(en_rect, _bbox_to_rect(k.get("bbox"))) >= 0.35 for k in ka_tokens):
                final_en.append(en_item)

        return ka_tokens + final_en, final_en, ka_tokens, "PaddleOCR+Tesseract-Kannada"
    except Exception:
        logger.exception("Mixed Tesseract-Kannada OCR failed; falling back to PaddleOCR+EasyOCR fusion.")
        items_en = _run_english_ocr(image)
        items_ka = _run_kannada_easyocr_fallback(image)
        return _fuse_mixed_results(items_en, items_ka), items_en, items_ka, "PaddleOCR+EasyOCR"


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


def _format_raw_text(items: List[Dict[str, Any]]) -> str:
    """Format sorted tokens into reading-order lines, joining same-row tokens with spaces."""
    if not items:
        return ""
    rows: List[Tuple[float, float, List[Tuple[float, str]]]] = []
    for it in items:
        x1, y1, _, y2 = _bbox_to_rect(it.get("bbox"))
        ymid = (y1 + y2) / 2.0
        h = max(1.0, y2 - y1)
        if rows and abs(ymid - rows[-1][0]) < max(16.0, max(h, rows[-1][1]) * 0.65):
            rows[-1][2].append((x1, it["text"]))
        else:
            rows.append((ymid, h, [(x1, it["text"])]))
    return "\n".join(" ".join(txt for _, txt in sorted(row_items, key=lambda x: x[0])) for _, _, row_items in rows)


def run_page_ocr(
    image: np.ndarray,
    page_number: int = 1,
    language: Optional[str] = "ka+en",
) -> Dict[str, Any]:
    """Execute OCR on a single preprocessed page for the requested language mode ('en', 'ka', or 'ka+en').

    Preserves existing English PaddleOCR behavior when language == 'en', while routing 'ka' and 'ka+en'
    through Kannada-optimized detection + Tesseract 5 tessdata_best recognition.
    """
    lang_mode = normalize_ocr_language(language)

    items_en: List[Dict[str, Any]] = []
    items_ka: List[Dict[str, Any]] = []

    if lang_mode == "en":
        items_en = _run_english_ocr(image)
        all_items = list(items_en)
        ocr_engine = "PaddleOCR"
        all_items = _sort_reading_order(all_items)
        raw_text = "\n".join(item["text"] for item in all_items)
    elif lang_mode == "ka":
        items_ka, ocr_engine = _run_kannada_ocr(image)
        all_items = _sort_reading_order(list(items_ka))
        raw_text = _format_raw_text(all_items)
    else:
        all_items, items_en, items_ka, ocr_engine = _run_mixed_ocr(image)
        all_items = _sort_reading_order(all_items)
        raw_text = _format_raw_text(all_items)

    confidences = [item["confidence"] for item in all_items if item["confidence"] > 0]
    overall_conf = round(float(np.mean(confidences)), 4) if confidences else 0.0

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
