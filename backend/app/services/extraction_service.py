import re
import difflib
from typing import List, Dict, Any, Optional, Tuple
import numpy as np

"""
RTC Land Record Structured Information Extraction Service.
Applies label-anchored spatial rules on Kannada and English OCR tokens with bounding boxes.
Extracts the 6 mandatory field groups per docs/MASTER_SPEC.md:
1. Survey Number and Hissa Number
2. Landowner Name(s) [Multi-owner support]
3. Total Land Extent (Acres and Guntas)
4. Village / Hobli / Taluk
5. Mutation Number
6. Crop Name and Cultivated Area [Multi-crop support]

Confidence Calculation:
-----------------------
- raw_ocr_confidence: The arithmetic mean of OCR token confidences returned by PaddleOCR for the value tokens.
- validation_confidence: Independent structural and domain rule score:
    validation_confidence = (0.50 * format_validity_score +
                             0.30 * anchor_proximity_score +
                             0.20 * domain_bounds_score)
  Missing fields receive raw_ocr_confidence = 0.0 and validation_confidence = 0.0.
  requires_human_review is True if raw_ocr_confidence < 0.40 or validation_confidence < 0.40.
"""

def _get_bbox_rect(bbox: Any) -> Tuple[float, float, float, float]:
    """Return (min_x, min_y, max_x, max_y) from any bbox format."""
    try:
        if isinstance(bbox, list) and len(bbox) >= 4 and isinstance(bbox[0], list):
            xs = [pt[0] for pt in bbox]
            ys = [pt[1] for pt in bbox]
            return float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys))
        elif isinstance(bbox, list) and len(bbox) == 4:
            return float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
    except Exception:
        pass
    return 0.0, 0.0, 0.0, 0.0

def _fuzzy_match(target: str, candidate: str, threshold: float = 0.70) -> bool:
    """Return True if candidate fuzzy-matches target or contains it."""
    candidate_clean = candidate.strip().lower()
    target_clean = target.strip().lower()
    if target_clean in candidate_clean:
        return True
    ratio = difflib.SequenceMatcher(None, target_clean, candidate_clean).ratio()
    return ratio >= threshold

def _find_adjacent_tokens(
    anchor_token: Dict[str, Any],
    all_tokens: List[Dict[str, Any]],
    direction: str = "right",
    max_dist: float = 500.0,
) -> List[Dict[str, Any]]:
    """Find OCR tokens positioned to the right or below the anchor token."""
    ax1, ay1, ax2, ay2 = _get_bbox_rect(anchor_token.get("bbox"))
    adjacent = []

    for t in all_tokens:
        if t is anchor_token:
            continue
        bx1, by1, bx2, by2 = _get_bbox_rect(t.get("bbox"))

        if direction == "right":
            # Same vertical row: significant vertical overlap
            overlap = max(0.0, min(ay2, by2) - max(ay1, by1))
            h = max(ay2 - ay1, 1.0)
            if (overlap / h >= 0.4) and (bx1 >= ax1 - 10) and (bx1 - ax2 <= max_dist):
                adjacent.append((bx1, t))
        elif direction == "below":
            # In the row below: horizontal overlap and below anchor
            h_overlap = max(0.0, min(ax2, bx2) - max(ax1, bx1))
            w = max(ax2 - ax1, 1.0)
            if (h_overlap / w >= 0.2) and (by1 >= ay1) and (by1 - ay2 <= max_dist):
                adjacent.append((by1, t))

    adjacent.sort(key=lambda item: item[0])
    return [item[1] for item in adjacent]

class RTCExtractor:
    def __init__(self, page_results: List[Dict[str, Any]]):
        self.pages = page_results
        self.all_tokens = []
        for p in page_results:
            page_num = p.get("page_number", 1)
            for box in p.get("bounding_boxes", []):
                t = dict(box)
                t["page_number"] = page_num
                self.all_tokens.append(t)

    # ---------------------------------------------------------
    # Field 1: Survey Number and Hissa Number
    # ---------------------------------------------------------
    def extract_survey_hissa(self) -> Dict[str, Any]:
        anchors = ["survey", "sy no", "sy.no", "ಸರ್ವೆ", "ಸರ್ವೇ", "ಹಿಸ್ಸಾ", "ಹಿಸ್ಸೆ"]
        val_tokens = []
        raw_text = None
        survey_no = None
        hissa_no = None
        anchor_matched = False

        # 1. Search for anchor tokens
        for t in self.all_tokens:
            text = t.get("text", "")
            if any(_fuzzy_match(a, text) for a in anchors):
                anchor_matched = True
                # Check if survey/hissa is inline in same token (e.g., "Survey No: 45/2" or "ಸರ್ವೆ: 45/2")
                m = re.search(r"(\d+)\s*(?:/|-|\s+)\s*([0-9a-zA-Z*]+)", text)
                if m:
                    survey_no, hissa_no = m.group(1), m.group(2)
                    raw_text = text
                    val_tokens = [t]
                    break
                # Otherwise look adjacent right
                right_tokens = _find_adjacent_tokens(t, self.all_tokens, "right", max_dist=300)
                for rt in right_tokens:
                    rm = re.search(r"(\d+)(?:\s*(?:/|-)\s*([0-9a-zA-Z*]+))?", rt.get("text", ""))
                    if rm:
                        survey_no = rm.group(1)
                        hissa_no = rm.group(2) if rm.group(2) else "1"
                        raw_text = rt.get("text", "")
                        val_tokens = [rt]
                        break
                if survey_no:
                    break

        # Fallback regex over all tokens
        if not survey_no:
            for t in self.all_tokens:
                m = re.search(r"\b(?:sy|survey|ಸರ್ವೆ)[\s\.:/]*(\d+)(?:[/ -]+([0-9a-zA-Z*]+))?\b", t.get("text", ""), re.IGNORECASE)
                if m:
                    survey_no = m.group(1)
                    hissa_no = m.group(2) or "1"
                    raw_text = t.get("text", "")
                    val_tokens = [t]
                    anchor_matched = True
                    break

        # Scoring
        if survey_no:
            ocr_conf = float(np.mean([t["confidence"] for t in val_tokens])) if val_tokens else 0.8
            # Validation formula: format check (digits present) + anchor proximity + completeness
            format_score = 1.0 if survey_no.isdigit() else 0.5
            anchor_score = 1.0 if anchor_matched else 0.4
            bounds_score = 1.0 if (hissa_no is not None) else 0.7
            val_conf = round(0.50 * format_score + 0.30 * anchor_score + 0.20 * bounds_score, 4)
            bbox = val_tokens[0].get("bbox") if val_tokens else None
            page = val_tokens[0].get("page_number", 1) if val_tokens else 1
            norm_val = f"{survey_no}/{hissa_no}" if hissa_no else survey_no
        else:
            ocr_conf = 0.0
            val_conf = 0.0
            norm_val = None
            bbox = None
            page = 1

        return {
            "field_key": "survey_hissa",
            "survey_number": survey_no,
            "hissa_number": hissa_no,
            "extracted_value": raw_text,
            "normalized_value": norm_val,
            "ocr_confidence": round(ocr_conf, 4),
            "validation_confidence": round(val_conf, 4),
            "requires_human_review": (ocr_conf < 0.40 or val_conf < 0.40 or norm_val is None),
            "bbox": bbox,
            "page_number": page,
        }

    # ---------------------------------------------------------
    # Field 2: Landowner Name(s) [Child Table Support]
    # ---------------------------------------------------------
    def extract_landowners(self) -> Dict[str, Any]:
        anchors = ["owner name", "owner", "landowner", "khatedar", "ಮಾಲೀಕರ ಹೆಸರು", "ಖಾತೆದಾರರ ಹೆಸರು", "ಖಾತೆ ಸಂಖ್ಯೆ", "ಹಿಡುವಳಿದಾರರ ಹೆಸರು", "ಮಾಲೀಕರು"]
        other_field_anchors = ["total extent", "extent", "area", "village", "hobli", "taluk", "survey", "mutation", "crop", "ವಿಸ್ತೀರ್ಣ", "ಗ್ರಾಮ", "ಹೋಬಳಿ", "ತಾಲ್ಲೂಕು", "ಮ್ಯುಟೇಶನ್", "ಬೆಳೆ"]
        owners = []
        val_tokens = []
        anchor_matched = False

        # 1. Check inline first (e.g. "Owner Name: Suresh Gowda" or "ಮಾಲೀಕರ ಹೆಸರು: ಸುರೇಶ್ ಗೌಡ")
        for t in self.all_tokens:
            text = t.get("text", "")
            m = re.search(r"(?:owner(?:\s*name)?|landowner|ಖಾತೆದಾರರ\s*ಹೆಸರು|ಮಾಲೀಕರ\s*ಹೆಸರು|ಹಿಡುವಳಿದಾರರ\s*ಹೆಸರು)[\s\.:]+([A-Za-z\u0C80-\u0CFF\s]{3,50})", text, re.IGNORECASE)
            if m:
                clean_name = m.group(1).strip()
                if not any(_fuzzy_match(a, clean_name) for a in other_field_anchors):
                    owners.append({"name": clean_name, "raw": text, "token": t})
                    val_tokens.append(t)
                    anchor_matched = True
                    break

        # 2. Check adjacent tokens if not found inline
        if not owners:
            for t in self.all_tokens:
                text = t.get("text", "")
                if any(_fuzzy_match(a, text) for a in anchors):
                    anchor_matched = True
                    # Check right first, then below
                    candidates = _find_adjacent_tokens(t, self.all_tokens, "right", max_dist=400)
                    if not candidates:
                        candidates = _find_adjacent_tokens(t, self.all_tokens, "below", max_dist=300)
                    for c in candidates:
                        ctext = c.get("text", "").strip()
                        cleaned = re.sub(r"[\d\.:/_-]", "", ctext).strip()
                        if len(cleaned) >= 3 and not any(_fuzzy_match(a, cleaned) for a in anchors + other_field_anchors):
                            owners.append({"name": cleaned, "raw": ctext, "token": c})
                            val_tokens.append(c)
                    if owners:
                        break

        # 3. Fallback: scan for common Kannada / English name structures
        if not owners:
            for t in self.all_tokens:
                text = t.get("text", "")
                m = re.search(r"(?:ಹೆಸರು|Name)[\s\.:]+([A-Za-z\u0C80-\u0CFF\s]{4,40})", text)
                if m:
                    clean_name = m.group(1).strip()
                    if not any(_fuzzy_match(a, clean_name) for a in other_field_anchors):
                        owners.append({"name": clean_name, "raw": text, "token": t})
                        val_tokens.append(t)
                        anchor_matched = True
                        break

        if owners:
            ocr_conf = float(np.mean([t["confidence"] for t in val_tokens])) if val_tokens else 0.75
            format_score = 1.0 if all(len(o["name"]) >= 3 for o in owners) else 0.5
            anchor_score = 1.0 if anchor_matched else 0.3
            bounds_score = 1.0
            val_conf = round(0.50 * format_score + 0.30 * anchor_score + 0.20 * bounds_score, 4)
            primary_name = owners[0]["name"]
            raw_text = "; ".join(o["raw"] for o in owners)
            bbox = val_tokens[0].get("bbox") if val_tokens else None
            page = val_tokens[0].get("page_number", 1) if val_tokens else 1
        else:
            ocr_conf = 0.0
            val_conf = 0.0
            primary_name = None
            raw_text = None
            bbox = None
            page = 1

        return {
            "field_key": "landowners",
            "owners_list": [{"name": o["name"], "sequence_no": idx + 1} for idx, o in enumerate(owners)],
            "extracted_value": raw_text,
            "normalized_value": primary_name,
            "ocr_confidence": round(ocr_conf, 4),
            "validation_confidence": round(val_conf, 4),
            "requires_human_review": (ocr_conf < 0.40 or val_conf < 0.40 or primary_name is None),
            "bbox": bbox,
            "page_number": page,
        }

    # ---------------------------------------------------------
    # Field 3: Total Land Extent (Acres and Guntas)
    # ---------------------------------------------------------
    def extract_land_extent(self) -> Dict[str, Any]:
        anchors = ["extent", "total extent", "area", "ವಿಸ್ತೀರ್ಣ", "ಒಟ್ಟು ವಿಸ್ತೀರ್ಣ", "ಎಕರೆ", "ಗುಂಟೆ", "acres", "guntas"]
        acres = None
        guntas = None
        val_tokens = []
        raw_text = None
        anchor_matched = False

        # Pattern: digits followed by Acre/Gunta or format "4-12" (4 acres, 12 guntas)
        extent_pattern = re.compile(r"(\d+)\s*(?:-|–|\.|\s*A\s*)\s*(\d{1,2})", re.IGNORECASE)

        for t in self.all_tokens:
            text = t.get("text", "")
            if any(_fuzzy_match(a, text) for a in anchors):
                anchor_matched = True
                # Check inline
                m = extent_pattern.search(text)
                if m:
                    acres, guntas = m.group(1), m.group(2)
                    raw_text = text
                    val_tokens = [t]
                    break
                # Check right tokens
                right_tokens = _find_adjacent_tokens(t, self.all_tokens, "right", max_dist=300)
                for rt in right_tokens:
                    rm = extent_pattern.search(rt.get("text", ""))
                    if rm:
                        acres, guntas = rm.group(1), rm.group(2)
                        raw_text = rt.get("text", "")
                        val_tokens = [rt]
                        break
                if acres is not None:
                    break

        if not acres:
            # Fallback scan for "X Acre Y Gunta" or "X ಎಕರೆ Y ಗುಂಟೆ"
            for t in self.all_tokens:
                text = t.get("text", "")
                m = re.search(r"(\d+)\s*(?:ಎಕರೆ|acre|ac)[,\s]+(\d+)\s*(?:ಗುಂಟೆ|gunta|gu|g)", text, re.IGNORECASE)
                if m:
                    acres, guntas = m.group(1), m.group(2)
                    raw_text = text
                    val_tokens = [t]
                    anchor_matched = True
                    break

        if acres is not None:
            ocr_conf = float(np.mean([t["confidence"] for t in val_tokens])) if val_tokens else 0.8
            # Domain check: guntas must be between 0 and 39 (40 guntas = 1 acre in Karnataka)
            g_int = int(guntas) if guntas and guntas.isdigit() else 0
            bounds_score = 1.0 if (0 <= g_int < 40) else 0.3
            format_score = 1.0 if acres.isdigit() else 0.5
            anchor_score = 1.0 if anchor_matched else 0.4
            val_conf = round(0.50 * format_score + 0.30 * anchor_score + 0.20 * bounds_score, 4)
            norm_val = f"{acres} Acres {guntas or 0} Guntas"
            bbox = val_tokens[0].get("bbox") if val_tokens else None
            page = val_tokens[0].get("page_number", 1) if val_tokens else 1
        else:
            ocr_conf = 0.0
            val_conf = 0.0
            norm_val = None
            bbox = None
            page = 1

        return {
            "field_key": "land_extent",
            "acres": float(acres) if acres and acres.isdigit() else None,
            "guntas": float(guntas) if guntas and guntas.isdigit() else None,
            "extracted_value": raw_text,
            "normalized_value": norm_val,
            "ocr_confidence": round(ocr_conf, 4),
            "validation_confidence": round(val_conf, 4),
            "requires_human_review": (ocr_conf < 0.40 or val_conf < 0.40 or acres is None),
            "bbox": bbox,
            "page_number": page,
        }

    # ---------------------------------------------------------
    # Field 4: Village / Hobli / Taluk
    # ---------------------------------------------------------
    def extract_location(self) -> Dict[str, Any]:
        village, hobli, taluk = None, None, None
        val_tokens = []
        raw_parts = []
        anchor_matched = False

        v_anchors = ["village", "ಗ್ರಾಮ"]
        h_anchors = ["hobli", "ಹೋಬಳಿ"]
        t_anchors = ["taluk", "taluka", "ತಾಲ್ಲೂಕು", "ತಾಲೂಕು"]

        for t in self.all_tokens:
            text = t.get("text", "")
            # Village
            if not village and any(_fuzzy_match(a, text) for a in v_anchors):
                anchor_matched = True
                m = re.search(r"(?:village|ಗ್ರಾಮ)[\s\.:]+([A-Za-z\u0C80-\u0CFF]+)", text, re.IGNORECASE)
                if m:
                    village = m.group(1).strip()
                    val_tokens.append(t)
                    raw_parts.append(text)
                else:
                    adj = _find_adjacent_tokens(t, self.all_tokens, "right", max_dist=200)
                    if adj:
                        village = re.sub(r"[\d\.:/_-]", "", adj[0].get("text", "")).strip()
                        val_tokens.append(adj[0])
                        raw_parts.append(adj[0].get("text", ""))

            # Hobli
            if not hobli and any(_fuzzy_match(a, text) for a in h_anchors):
                anchor_matched = True
                m = re.search(r"(?:hobli|ಹೋಬಳಿ)[\s\.:]+([A-Za-z\u0C80-\u0CFF]+)", text, re.IGNORECASE)
                if m:
                    hobli = m.group(1).strip()
                    val_tokens.append(t)
                    raw_parts.append(text)
                else:
                    adj = _find_adjacent_tokens(t, self.all_tokens, "right", max_dist=200)
                    if adj:
                        hobli = re.sub(r"[\d\.:/_-]", "", adj[0].get("text", "")).strip()
                        val_tokens.append(adj[0])
                        raw_parts.append(adj[0].get("text", ""))

            # Taluk
            if not taluk and any(_fuzzy_match(a, text) for a in t_anchors):
                anchor_matched = True
                m = re.search(r"(?:taluk|taluka|ತಾಲ್ಲೂಕು|ತಾಲೂಕು)[\s\.:]+([A-Za-z\u0C80-\u0CFF]+)", text, re.IGNORECASE)
                if m:
                    taluk = m.group(1).strip()
                    val_tokens.append(t)
                    raw_parts.append(text)
                else:
                    adj = _find_adjacent_tokens(t, self.all_tokens, "right", max_dist=200)
                    if adj:
                        taluk = re.sub(r"[\d\.:/_-]", "", adj[0].get("text", "")).strip()
                        val_tokens.append(adj[0])
                        raw_parts.append(adj[0].get("text", ""))

        if village or hobli or taluk:
            ocr_conf = float(np.mean([t["confidence"] for t in val_tokens])) if val_tokens else 0.8
            # Completeness: all 3 present = 1.0, 2 = 0.7, 1 = 0.4
            present_cnt = sum(1 for x in [village, hobli, taluk] if x)
            bounds_score = 1.0 if present_cnt == 3 else (0.7 if present_cnt == 2 else 0.4)
            format_score = 1.0
            anchor_score = 1.0 if anchor_matched else 0.5
            val_conf = round(0.50 * format_score + 0.30 * anchor_score + 0.20 * bounds_score, 4)
            norm_val = ", ".join(filter(None, [f"Village: {village}" if village else None,
                                               f"Hobli: {hobli}" if hobli else None,
                                               f"Taluk: {taluk}" if taluk else None]))
            bbox = val_tokens[0].get("bbox") if val_tokens else None
            page = val_tokens[0].get("page_number", 1) if val_tokens else 1
            raw_text = "; ".join(raw_parts)
        else:
            ocr_conf = 0.0
            val_conf = 0.0
            norm_val = None
            raw_text = None
            bbox = None
            page = 1

        return {
            "field_key": "location",
            "village": village,
            "hobli": hobli,
            "taluk": taluk,
            "extracted_value": raw_text,
            "normalized_value": norm_val,
            "ocr_confidence": round(ocr_conf, 4),
            "validation_confidence": round(val_conf, 4),
            "requires_human_review": (ocr_conf < 0.40 or val_conf < 0.40 or village is None),
            "bbox": bbox,
            "page_number": page,
        }

    # ---------------------------------------------------------
    # Field 5: Mutation Number
    # ---------------------------------------------------------
    def extract_mutation_number(self) -> Dict[str, Any]:
        anchors = ["mutation", "mr no", "m.r. no", "mr number", "ಮ್ಯುಟೇಶನ್", "ಮ್ಯುಟೇಶನ್ ಸಂಖ್ಯೆ", "ಎಂ.ಆರ್", "ಆರ್.ಆರ್"]
        mutation_no = None
        val_tokens = []
        raw_text = None
        anchor_matched = False

        for t in self.all_tokens:
            text = t.get("text", "")
            if any(_fuzzy_match(a, text) for a in anchors):
                anchor_matched = True
                # Match e.g. "Mutation No: MR-45/2023" or "MR No. 124"
                m = re.search(r"(?:mutation(?:\s*(?:no|number|num))?|mr(?:\s*(?:no|number|num))?|ಮ್ಯುಟೇಶನ್(?:\s*ಸಂಖ್ಯೆ)?|ಎಂ\.?ಆರ್\.?)[\s\.:/]+([A-Za-z0-9/-]+)", text, re.IGNORECASE)
                if m and len(m.group(1)) >= 2 and m.group(1).lower() not in ["no", "number", "num"]:
                    mutation_no = m.group(1).strip()
                    raw_text = text
                    val_tokens = [t]
                    break
                adj = _find_adjacent_tokens(t, self.all_tokens, "right", max_dist=250)
                if adj:
                    candidate_text = adj[0].get("text", "").strip()
                    if re.search(r"[0-9]", candidate_text) and candidate_text.lower() not in ["no", "number", "num"]:
                        mutation_no = candidate_text
                        raw_text = candidate_text
                        val_tokens = [adj[0]]
                        break

        # If not present on RTC, it is legally valid for Mutation No to be null
        if mutation_no:
            ocr_conf = float(np.mean([t["confidence"] for t in val_tokens])) if val_tokens else 0.8
            format_score = 1.0 if any(c.isdigit() for c in mutation_no) else 0.5
            anchor_score = 1.0 if anchor_matched else 0.4
            bounds_score = 1.0
            val_conf = round(0.50 * format_score + 0.30 * anchor_score + 0.20 * bounds_score, 4)
            bbox = val_tokens[0].get("bbox") if val_tokens else None
            page = val_tokens[0].get("page_number", 1) if val_tokens else 1
        else:
            # Explicit requirement: Missing fields must be null with confidence 0.0
            ocr_conf = 0.0
            val_conf = 0.0
            mutation_no = None
            raw_text = None
            bbox = None
            page = 1

        return {
            "field_key": "mutation_number",
            "mutation_number": mutation_no,
            "extracted_value": raw_text,
            "normalized_value": mutation_no,
            "ocr_confidence": round(ocr_conf, 4),
            "validation_confidence": round(val_conf, 4),
            "requires_human_review": (ocr_conf < 0.40 or val_conf < 0.40 or mutation_no is None),
            "bbox": bbox,
            "page_number": page,
        }

    # ---------------------------------------------------------
    # Field 6: Crop Name and Cultivated Area [Child Table Support]
    # ---------------------------------------------------------
    def extract_crops(self) -> Dict[str, Any]:
        anchors = ["crop name", "crop", "cultivated", "ಬೆಳೆಯ ಹೆಸರು", "ಬೆಳೆ", "ಸಾಗುವಳಿ ವಿಸ್ತೀರ್ಣ", "ಸಾಗುವಳಿ", "ಹಂಗಾಮು"]
        crops = []
        val_tokens = []
        anchor_matched = False

        # 1. Check inline first (e.g. "Crop Name: Ragi 2-00" or "ಬೆಳೆ: ಭತ್ತ 1-10")
        for t in self.all_tokens:
            text = t.get("text", "")
            m = re.search(r"(?:crop(?:\s*name)?|ಬೆಳೆ(?:ಯ\s*ಹೆಸರು)?)[\s\.:]+([A-Za-z\u0C80-\u0CFF]+)(?:\s*(?:[-:\s]+(\d+)\s*(?:-|–|\.|\s*A\s*)\s*(\d+))?)?", text, re.IGNORECASE)
            if m and len(m.group(1)) >= 3 and not any(_fuzzy_match(a, m.group(1)) for a in anchors):
                c_name = m.group(1).strip()
                c_acres = float(m.group(2)) if m.group(2) else None
                c_guntas = float(m.group(3)) if m.group(3) else None
                crops.append({
                    "crop_name": c_name,
                    "cultivated_acres": c_acres,
                    "cultivated_guntas": c_guntas,
                    "raw": text,
                    "token": t,
                })
                val_tokens.append(t)
                anchor_matched = True

        # 2. Check adjacent if not found inline
        if not crops:
            for t in self.all_tokens:
                text = t.get("text", "")
                if any(_fuzzy_match(a, text) for a in anchors):
                    anchor_matched = True
                    adj = _find_adjacent_tokens(t, self.all_tokens, "right", max_dist=400) + \
                          _find_adjacent_tokens(t, self.all_tokens, "below", max_dist=300)
                    for c in adj:
                        ctext = c.get("text", "").strip()
                        m = re.search(r"([A-Za-z\u0C80-\u0CFF]+)\s*(?:[-:\s]+(\d+)\s*(?:-|–|\.)\s*(\d+))?", ctext)
                        if m and len(m.group(1)) >= 3 and not any(_fuzzy_match(a, m.group(1)) for a in anchors):
                            c_name = m.group(1)
                            c_acres = float(m.group(2)) if m.group(2) else None
                            c_guntas = float(m.group(3)) if m.group(3) else None
                            crops.append({
                                "crop_name": c_name,
                                "cultivated_acres": c_acres,
                                "cultivated_guntas": c_guntas,
                                "raw": ctext,
                                "token": c,
                            })
                            val_tokens.append(c)

        if crops:
            ocr_conf = float(np.mean([t["confidence"] for t in val_tokens])) if val_tokens else 0.75
            format_score = 1.0 if all(c["crop_name"] for c in crops) else 0.5
            anchor_score = 1.0 if anchor_matched else 0.4
            bounds_score = 1.0
            val_conf = round(0.50 * format_score + 0.30 * anchor_score + 0.20 * bounds_score, 4)
            norm_val = "; ".join(f"{c['crop_name']} ({c['cultivated_acres'] or 0}A {c['cultivated_guntas'] or 0}G)" for c in crops)
            raw_text = "; ".join(c["raw"] for c in crops)
            bbox = val_tokens[0].get("bbox") if val_tokens else None
            page = val_tokens[0].get("page_number", 1) if val_tokens else 1
        else:
            ocr_conf = 0.0
            val_conf = 0.0
            norm_val = None
            raw_text = None
            bbox = None
            page = 1

        return {
            "field_key": "crops",
            "crops_list": crops,
            "extracted_value": raw_text,
            "normalized_value": norm_val,
            "ocr_confidence": round(ocr_conf, 4),
            "validation_confidence": round(val_conf, 4),
            "requires_human_review": (ocr_conf < 0.40 or val_conf < 0.40 or norm_val is None),
            "bbox": bbox,
            "page_number": page,
        }

    def extract_all(self) -> Dict[str, Any]:
        """Extract all 6 predefined field groups."""
        return {
            "survey_hissa": self.extract_survey_hissa(),
            "landowners": self.extract_landowners(),
            "land_extent": self.extract_land_extent(),
            "location": self.extract_location(),
            "mutation_number": self.extract_mutation_number(),
            "crops": self.extract_crops(),
        }
