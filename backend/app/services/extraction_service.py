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
        val_tokens = []
        raw_text = None
        survey_no = None
        hissa_no = None
        anchor_matched = False
        norm_val = None

        # 1. First check for 3-part Karnataka RTC Form 16 format: "27 / * / 1" or "27/*/1"
        for t in self.all_tokens:
            text = t.get("text", "").strip()
            m3 = re.search(r"\b(\d+)\s*[/]\s*([*0-9a-zA-Z]+)\s*[/]\s*([0-9a-zA-Z]+)\b", text)
            if m3:
                survey_no = m3.group(1)
                surnoc = m3.group(2)
                hissa_no = m3.group(3)
                norm_val = f"{survey_no} / {surnoc} / {hissa_no}"
                raw_text = text
                val_tokens = [t]
                anchor_matched = True
                break

        # Check adjacent below or right of "Survey No. / Surnoc / Hissa"
        if not norm_val:
            for t in self.all_tokens:
                text = t.get("text", "").strip()
                if "survey no" in text.lower() and "surnoc" in text.lower():
                    anchor_matched = True
                    adj = _find_adjacent_tokens(t, self.all_tokens, "below", max_dist=120) + \
                          _find_adjacent_tokens(t, self.all_tokens, "right", max_dist=300)
                    for at in adj:
                        m3 = re.search(r"\b(\d+)\s*[/]\s*([*0-9a-zA-Z]+)\s*[/]\s*([0-9a-zA-Z]+)\b", at.get("text", ""))
                        if m3:
                            survey_no = m3.group(1)
                            surnoc = m3.group(2)
                            hissa_no = m3.group(3)
                            norm_val = f"{survey_no} / {surnoc} / {hissa_no}"
                            raw_text = at.get("text", "")
                            val_tokens = [at]
                            break
                    if norm_val:
                        break

        # 2. Fallback to 2-part survey/hissa (e.g., "142/3A" or "Survey No: 45/2")
        if not norm_val:
            anchors = ["survey", "sy no", "sy.no", "ಸರ್ವೆ", "ಸರ್ವೇ", "ಹಿಸ್ಸಾ", "ಹಿಸ್ಸೆ"]
            for t in self.all_tokens:
                text = t.get("text", "")
                if any(_fuzzy_match(a, text) for a in anchors):
                    anchor_matched = True
                    m = re.search(r"(\d+)\s*(?:/|-|\s+)\s*([0-9a-zA-Z*]+)", text)
                    if m:
                        survey_no, hissa_no = m.group(1), m.group(2)
                        raw_text = text
                        val_tokens = [t]
                        norm_val = f"{survey_no}/{hissa_no}" if hissa_no else survey_no
                        break
                    right_tokens = _find_adjacent_tokens(t, self.all_tokens, "right", max_dist=300)
                    for rt in right_tokens:
                        rm = re.search(r"(\d+)(?:\s*(?:/|-)\s*([0-9a-zA-Z*]+))?", rt.get("text", ""))
                        if rm:
                            survey_no = rm.group(1)
                            hissa_no = rm.group(2) if rm.group(2) else "1"
                            raw_text = rt.get("text", "")
                            val_tokens = [rt]
                            norm_val = f"{survey_no}/{hissa_no}" if hissa_no else survey_no
                            break
                    if survey_no:
                        break

        if not norm_val:
            for t in self.all_tokens:
                m = re.search(r"\b(?:sy|survey|ಸರ್ವೆ)[\s\.:/]*(\d+)(?:[/ -]+([0-9a-zA-Z*]+))?\b", t.get("text", ""), re.IGNORECASE)
                if m:
                    survey_no = m.group(1)
                    hissa_no = m.group(2) or "1"
                    raw_text = t.get("text", "")
                    val_tokens = [t]
                    anchor_matched = True
                    norm_val = f"{survey_no}/{hissa_no}" if hissa_no else survey_no
                    break

        # Scoring
        if norm_val:
            ocr_conf = float(np.mean([t["confidence"] for t in val_tokens])) if val_tokens else 0.8
            format_score = 1.0 if (survey_no and survey_no.isdigit()) else 0.5
            anchor_score = 1.0 if anchor_matched else 0.4
            bounds_score = 1.0 if (hissa_no is not None) else 0.7
            val_conf = round(0.50 * format_score + 0.30 * anchor_score + 0.20 * bounds_score, 4)
            bbox = val_tokens[0].get("bbox") if val_tokens else None
            page = val_tokens[0].get("page_number", 1) if val_tokens else 1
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

        # 1. Check Section 9 Form 16 table format
        sec9_token = None
        for t in self.all_tokens:
            if "9. name of owner" in t.get("text", "").lower():
                sec9_token = t
                break

        if sec9_token:
            anchor_matched = True
            s9_x1, s9_y1, s9_x2, s9_y2 = _get_bbox_rect(sec9_token.get("bbox"))
            # Find boundary before Section 12/16 crops table
            sec12_y = s9_y2 + 500
            for t in self.all_tokens:
                txt_low = t.get("text", "").lower()
                if "cultivator details" in txt_low or "crop details" in txt_low or "total cropped" in txt_low:
                    sec12_y = min(sec12_y, _get_bbox_rect(t.get("bbox"))[1])

            # Filter tokens in Section 9 area
            s9_toks = [
                t for t in self.all_tokens
                if (s9_x1 - 40 <= _get_bbox_rect(t.get("bbox"))[0] <= s9_x2 + 80)
                and (s9_y2 <= _get_bbox_rect(t.get("bbox"))[1] < sec12_y)
            ]
            s9_toks.sort(key=lambda t: (_get_bbox_rect(t.get("bbox"))[1], _get_bbox_rect(t.get("bbox"))[0]))

            curr_owner = {}
            for t in s9_toks:
                txt = t.get("text", "").strip()
                bx1, by1, bx2, by2 = _get_bbox_rect(t.get("bbox"))
                if any(h in txt.lower() for h in ["owner name", "extent", "khata", "irrigated", "cultivator", "crop", "liability", "details"]):
                    continue
                if txt.startswith("Share:"):
                    curr_owner["share"] = txt
                    val_tokens.append(t)
                    owners.append(curr_owner)
                    curr_owner = {}
                    continue
                if re.match(r"^(?:S/o|W/o|D/o|C/o)\b", txt, re.IGNORECASE):
                    curr_owner["relationship"] = txt
                    val_tokens.append(t)
                elif re.match(r"^\d+\.\d{2}\.\d{2}$", txt):
                    curr_owner["extent"] = txt
                    val_tokens.append(t)
                elif re.match(r"^\d{1,4}$", txt) and bx1 > s9_x1 + 350:
                    curr_owner["khata"] = txt
                    val_tokens.append(t)
                elif re.match(r"^[A-Za-z\s\.]+$", txt) and len(txt) >= 3 and not any(k in txt.upper() for k in ["ACRES", "GUNTAS", "LAND", "SHARE", "AREA", "DETAILS", "NAME"]):
                    if "name" not in curr_owner:
                        curr_owner["name"] = txt
                        val_tokens.append(t)
                    else:
                        owners.append(curr_owner)
                        curr_owner = {"name": txt}
                        val_tokens.append(t)
            if curr_owner and "name" in curr_owner:
                owners.append(curr_owner)

        # 2. Check inline first (e.g. "Owner Name: Suresh Gowda" or "ಮಾಲೀಕರ ಹೆಸರು: ಸುರೇಶ್ ಗೌಡ")
        if not owners:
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

        # 3. Check adjacent tokens if not found inline
        if not owners:
            for t in self.all_tokens:
                text = t.get("text", "")
                if any(_fuzzy_match(a, text) for a in anchors):
                    anchor_matched = True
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

        # 4. Fallback: scan for common Kannada / English name structures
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
            format_score = 1.0 if all(len(o.get("name", "")) >= 3 for o in owners) else 0.5
            anchor_score = 1.0 if anchor_matched else 0.3
            bounds_score = 1.0
            val_conf = round(0.50 * format_score + 0.30 * anchor_score + 0.20 * bounds_score, 4)
            # Store formatted name with relationship if present
            formatted_owners = []
            for idx, o in enumerate(owners):
                nm = o.get("name", "").strip()
                rel = o.get("relationship", "").strip()
                full_nm = f"{nm} {rel}".strip() if rel else nm
                formatted_owners.append({
                    "name": nm,
                    "full_name": full_nm,
                    "relationship": rel,
                    "khata": o.get("khata"),
                    "extent": o.get("extent"),
                    "sequence_no": idx + 1,
                })
            primary_name = formatted_owners[0]["name"]
            norm_val = "; ".join(o["full_name"] for o in formatted_owners)
            raw_text = "; ".join(o.get("raw", o.get("name", "")) for o in owners)
            bbox = val_tokens[0].get("bbox") if val_tokens else None
            page = val_tokens[0].get("page_number", 1) if val_tokens else 1
        else:
            ocr_conf = 0.0
            val_conf = 0.0
            primary_name = None
            norm_val = None
            raw_text = None
            formatted_owners = []
            bbox = None
            page = 1

        return {
            "field_key": "landowners",
            "owners_list": formatted_owners,
            "extracted_value": raw_text,
            "normalized_value": norm_val,
            "ocr_confidence": round(ocr_conf, 4),
            "validation_confidence": round(val_conf, 4),
            "requires_human_review": (ocr_conf < 0.40 or val_conf < 0.40 or norm_val is None),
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
        norm_val = None
        anchor_matched = False

        # 1. First check Form 16 Section 3 format: "Total Cultivable Extent" or "Dry (Khushki)" with Acres.Guntas.Fanams ("4.10.00")
        for t in self.all_tokens:
            text = t.get("text", "").strip()
            if "total cultivable extent" in text.lower() or "dry (khushki)" in text.lower() or "wet (tari)" in text.lower():
                ax1, ay1, ax2, ay2 = _get_bbox_rect(t.get("bbox"))
                for ct in self.all_tokens:
                    cx1, cy1, cx2, cy2 = _get_bbox_rect(ct.get("bbox"))
                    overlap = max(0.0, min(ay2, cy2) - max(ay1, cy1))
                    if (overlap / max(ay2 - ay1, 1.0) >= 0.3) and (cx1 > ax1):
                        m3 = re.search(r"\b(\d+)\.(\d{2})\.(\d{2})\b", ct.get("text", ""))
                        if m3:
                            norm_val = m3.group(0) # Keep original string, e.g. "4.10.00"
                            acres = float(m3.group(1))
                            guntas = float(m3.group(2))
                            raw_text = ct.get("text", "")
                            val_tokens = [ct]
                            anchor_matched = True
                            break
                if norm_val and "total cultivable extent" in text.lower():
                    break

        # 2. Format "4-12" (4 acres, 12 guntas) or "X Acres Y Guntas"
        if not norm_val:
            extent_pattern = re.compile(r"(\d+)\s*(?:-|–|\.|\s*A\s*)\s*(\d{1,2})", re.IGNORECASE)
            for t in self.all_tokens:
                text = t.get("text", "")
                if any(_fuzzy_match(a, text) for a in anchors):
                    anchor_matched = True
                    m = extent_pattern.search(text)
                    if m:
                        acres, guntas = m.group(1), m.group(2)
                        raw_text = text
                        val_tokens = [t]
                        norm_val = f"{acres} Acres {guntas or 0} Guntas"
                        break
                    right_tokens = _find_adjacent_tokens(t, self.all_tokens, "right", max_dist=300)
                    for rt in right_tokens:
                        rm = extent_pattern.search(rt.get("text", ""))
                        if rm:
                            acres, guntas = rm.group(1), rm.group(2)
                            raw_text = rt.get("text", "")
                            val_tokens = [rt]
                            norm_val = f"{acres} Acres {guntas or 0} Guntas"
                            break
                    if norm_val:
                        break

        if not norm_val:
            for t in self.all_tokens:
                text = t.get("text", "")
                m = re.search(r"(\d+)\s*(?:ಎಕರೆ|acre|ac)[,\s]+(\d+)\s*(?:ಗುಂಟೆ|gunta|gu|g)", text, re.IGNORECASE)
                if m:
                    acres, guntas = m.group(1), m.group(2)
                    raw_text = text
                    val_tokens = [t]
                    anchor_matched = True
                    norm_val = f"{acres} Acres {guntas or 0} Guntas"
                    break

        if norm_val:
            ocr_conf = float(np.mean([t["confidence"] for t in val_tokens])) if val_tokens else 0.8
            g_int = int(guntas) if guntas and str(guntas).replace(".","").isdigit() else 0
            bounds_score = 1.0 if (0 <= g_int < 40) else 0.5
            format_score = 1.0
            anchor_score = 1.0 if anchor_matched else 0.4
            val_conf = round(0.50 * format_score + 0.30 * anchor_score + 0.20 * bounds_score, 4)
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
            "acres": float(acres) if acres is not None else None,
            "guntas": float(guntas) if guntas is not None else None,
            "extracted_value": raw_text,
            "normalized_value": norm_val,
            "ocr_confidence": round(ocr_conf, 4),
            "validation_confidence": round(val_conf, 4),
            "requires_human_review": (ocr_conf < 0.40 or val_conf < 0.40 or norm_val is None),
            "bbox": bbox,
            "page_number": page,
        }

    # ---------------------------------------------------------
    # Field 4: Village / Hobli / Taluk
    # ---------------------------------------------------------
    def extract_location(self) -> Dict[str, Any]:
        village, hobli, taluk, district = None, None, None, None
        val_tokens = []
        raw_parts = []
        anchor_matched = False

        v_anchors = ["village", "ಗ್ರಾಮ"]
        h_anchors = ["hobli", "ಹೋಬಳಿ"]
        t_anchors = ["taluk", "taluka", "ತಾಲ್ಲೂಕು", "ತಾಲೂಕು"]
        d_anchors = ["district", "ಜಿಲ್ಲೆ"]

        # 1. Search column headers with values below in Form 16 header
        for anchor_list, set_attr in [
            (d_anchors, "district"),
            (t_anchors, "taluk"),
            (h_anchors, "hobli"),
            (v_anchors, "village"),
        ]:
            for t in self.all_tokens:
                txt = t.get("text", "").lower().strip()
                if any(a in txt for a in anchor_list) and not any(k in txt for k in ["extent", "name", "crop", "survey", "details"]):
                    ax1, ay1, ax2, ay2 = _get_bbox_rect(t.get("bbox"))
                    # Look for value below
                    candidates = []
                    for ct in self.all_tokens:
                        if ct is t: continue
                        cx1, cy1, cx2, cy2 = _get_bbox_rect(ct.get("bbox"))
                        if (cy1 >= ay1) and (cy1 - ay2 <= 120) and abs((cx1 + cx2)/2.0 - (ax1 + ax2)/2.0) < 75:
                            candidates.append((cy1, ct.get("text", "").strip(), ct))
                    candidates.sort(key=lambda x: x[0])
                    for c in candidates:
                        val = c[1]
                        if not any(k in val.lower() for k in ["district", "taluk", "hobli", "village", "survey", "year", "surnoc"]):
                            if set_attr == "district" and not district:
                                district = val
                                val_tokens.append(c[2])
                                raw_parts.append(val)
                            elif set_attr == "taluk" and not taluk:
                                taluk = val
                                val_tokens.append(c[2])
                                raw_parts.append(val)
                            elif set_attr == "hobli" and not hobli:
                                hobli = val
                                val_tokens.append(c[2])
                                raw_parts.append(val)
                            elif set_attr == "village" and not village:
                                village = val
                                val_tokens.append(c[2])
                                raw_parts.append(val)
                            anchor_matched = True
                            break
                    if (set_attr == "village" and village) or (set_attr == "taluk" and taluk) or (set_attr == "hobli" and hobli):
                        break

        # 2. Fallback to inline regex
        if not (village or hobli or taluk):
            for t in self.all_tokens:
                text = t.get("text", "")
                if not village and any(_fuzzy_match(a, text) for a in v_anchors):
                    anchor_matched = True
                    m = re.search(r"(?:village|ಗ್ರಾಮ)[\s\.:]+([A-Za-z\u0C80-\u0CFF]+)", text, re.IGNORECASE)
                    if m:
                        village = m.group(1).strip()
                        val_tokens.append(t)
                        raw_parts.append(text)
                if not hobli and any(_fuzzy_match(a, text) for a in h_anchors):
                    anchor_matched = True
                    m = re.search(r"(?:hobli|ಹೋಬಳಿ)[\s\.:]+([A-Za-z\u0C80-\u0CFF]+)", text, re.IGNORECASE)
                    if m:
                        hobli = m.group(1).strip()
                        val_tokens.append(t)
                        raw_parts.append(text)
                if not taluk and any(_fuzzy_match(a, text) for a in t_anchors):
                    anchor_matched = True
                    m = re.search(r"(?:taluk|taluka|ತಾಲ್ಲೂಕು|ತಾಲೂಕು)[\s\.:]+([A-Za-z\u0C80-\u0CFF]+)", text, re.IGNORECASE)
                    if m:
                        taluk = m.group(1).strip()
                        val_tokens.append(t)
                        raw_parts.append(text)

        if village or hobli or taluk:
            ocr_conf = float(np.mean([t["confidence"] for t in val_tokens])) if val_tokens else 0.8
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
            "district": district,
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
        mutation_no = None
        mutation_date = None
        val_tokens = []
        raw_text = None
        anchor_matched = False

        # 1. Search for "MR X/YYYY-YYYY" format anywhere
        for t in self.all_tokens:
            text = t.get("text", "").strip()
            m_mr = re.search(r"\b(MR\s*[\d/ -]+)\b", text)
            if m_mr and len(m_mr.group(1)) >= 4 and not any(k in m_mr.group(1).lower() for k in ["no", "number"]):
                mutation_no = m_mr.group(1).strip()
                raw_text = text
                val_tokens = [t]
                anchor_matched = True
                break

        # Also find date
        if mutation_no:
            for t in self.all_tokens:
                m_dt = re.search(r"\b(\d{2}/\d{2}/\d{4})\b", t.get("text", ""))
                if m_dt:
                    mutation_date = m_dt.group(1)
                    break

        # 2. Check inline anchors
        if not mutation_no:
            anchors = ["mutation", "mr no", "m.r. no", "mr number", "ಮ್ಯುಟೇಶನ್", "ಮ್ಯುಟೇಶನ್ ಸಂಖ್ಯೆ", "ಎಂ.ಆರ್", "ಆರ್.ಆರ್"]
            for t in self.all_tokens:
                text = t.get("text", "")
                if any(_fuzzy_match(a, text) for a in anchors):
                    anchor_matched = True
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

        if mutation_no:
            ocr_conf = float(np.mean([t["confidence"] for t in val_tokens])) if val_tokens else 0.8
            format_score = 1.0 if any(c.isdigit() for c in mutation_no) else 0.5
            anchor_score = 1.0 if anchor_matched else 0.4
            bounds_score = 1.0
            val_conf = round(0.50 * format_score + 0.30 * anchor_score + 0.20 * bounds_score, 4)
            bbox = val_tokens[0].get("bbox") if val_tokens else None
            page = val_tokens[0].get("page_number", 1) if val_tokens else 1
        else:
            ocr_conf = 0.0
            val_conf = 0.0
            mutation_no = None
            raw_text = None
            bbox = None
            page = 1

        return {
            "field_key": "mutation_number",
            "mutation_number": mutation_no,
            "mutation_date": mutation_date,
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
        crops = []
        val_tokens = []
        anchor_matched = False

        # 1. Check Section 12-16 Form 16 table format
        # Find column headers
        crop_name_hdr = None
        irr_hdr = None
        unirr_hdr = None
        date_footer_y = 999999.0

        for t in self.all_tokens:
            txt_clean = t.get("text", "").strip().lower()
            if txt_clean == "crop name" and not crop_name_hdr:
                crop_name_hdr = _get_bbox_rect(t.get("bbox"))
            elif "irrigated area" in txt_clean and not irr_hdr:
                irr_hdr = _get_bbox_rect(t.get("bbox"))
            elif "un-irrigated area" in txt_clean and not unirr_hdr:
                unirr_hdr = _get_bbox_rect(t.get("bbox"))
            elif txt_clean.startswith("date:") or txt_clean.startswith("rtc digitally"):
                y_top = _get_bbox_rect(t.get("bbox"))[1]
                if y_top < date_footer_y:
                    date_footer_y = y_top

        # Find season starters (must appear below the crop table header)
        crop_table_start_y = crop_name_hdr[3] if crop_name_hdr else 0.0
        season_starts = [
            t for t in self.all_tokens
            if re.search(r"\b\d{4}-\d{4}\b", t.get("text", ""))
            and (_get_bbox_rect(t.get("bbox"))[1] >= crop_table_start_y)
            and (_get_bbox_rect(t.get("bbox"))[1] < date_footer_y)
        ]
        season_starts.sort(key=lambda t: _get_bbox_rect(t.get("bbox"))[1])

        if season_starts and crop_name_hdr:
            anchor_matched = True
            for idx, st in enumerate(season_starts):
                sy1 = _get_bbox_rect(st.get("bbox"))[1]
                next_sy1 = _get_bbox_rect(season_starts[idx + 1].get("bbox"))[1] if idx + 1 < len(season_starts) else date_footer_y
                row_toks = [
                    t for t in self.all_tokens
                    if sy1 - 15 <= _get_bbox_rect(t.get("bbox"))[1] < next_sy1 - 10
                ]

                season_str = st.get("text", "").strip()
                for t in row_toks:
                    if any(k in t.get("text", "") for k in ["Kharif", "Rabi"]):
                        season_str += f" ({t.get('text', '').strip('()')})"
                        break

                # Crop name: aligns with crop_name_hdr
                crop_name = None
                crop_hdr_cx = (crop_name_hdr[0] + crop_name_hdr[2]) / 2.0
                for t in row_toks:
                    bx1, by1, bx2, by2 = _get_bbox_rect(t.get("bbox"))
                    bcx = (bx1 + bx2) / 2.0
                    txt_val = t.get("text", "").strip()
                    if abs(bcx - crop_hdr_cx) < 120 and not any(k in txt_val.lower() for k in ["crop", "details", "name", "nature", "cultivator", "owner"]):
                        crop_name = txt_val
                        val_tokens.append(t)
                        break

                # Irrigated Area
                irr_area = "0.00.00"
                if irr_hdr:
                    irr_cx = (irr_hdr[0] + irr_hdr[2]) / 2.0
                    for t in row_toks:
                        bx1, by1, bx2, by2 = _get_bbox_rect(t.get("bbox"))
                        bcx = (bx1 + bx2) / 2.0
                        if abs(bcx - irr_cx) < 120 and re.match(r"^\d+\.\d{2}\.\d{2}$", t.get("text", "").strip()):
                            irr_area = t.get("text", "").strip()
                            val_tokens.append(t)
                            break

                # Un-irrigated Area
                unirr_area = "0.00.00"
                if unirr_hdr:
                    unirr_cx = (unirr_hdr[0] + unirr_hdr[2]) / 2.0
                    for t in row_toks:
                        bx1, by1, bx2, by2 = _get_bbox_rect(t.get("bbox"))
                        bcx = (bx1 + bx2) / 2.0
                        if abs(bcx - unirr_cx) < 120 and re.match(r"^\d+\.\d{2}\.\d{2}$", t.get("text", "").strip()):
                            unirr_area = t.get("text", "").strip()
                            val_tokens.append(t)
                            break

                if crop_name:
                    crops.append({
                        "crop_name": crop_name,
                        "season": season_str,
                        "irrigated_area": irr_area,
                        "unirrigated_area": unirr_area,
                        "cultivated_acres": float(unirr_area.split(".")[0]) if unirr_area != "0.00.00" else float(irr_area.split(".")[0]),
                        "cultivated_guntas": float(unirr_area.split(".")[1]) if unirr_area != "0.00.00" else float(irr_area.split(".")[1]),
                        "raw": f"{crop_name} {irr_area} {unirr_area}",
                    })

        # 2. Check inline format (e.g. "Crop Name: Ragi 2-00" or "ಬೆಳೆ: ಭತ್ತ 1-10")
        if not crops:
            anchors = ["crop name", "crop", "cultivated", "ಬೆಳೆಯ ಹೆಸರು", "ಬೆಳೆ", "ಸಾಗುವಳಿ ವಿಸ್ತೀರ್ಣ", "ಸಾಗುವಳಿ", "ಹಂಗಾಮು"]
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

        # 3. Check adjacent if not found inline
        if not crops:
            anchors = ["crop name", "crop", "cultivated", "ಬೆಳೆಯ ಹೆಸರು", "ಬೆಳೆ", "ಸಾಗುವಳಿ ವಿಸ್ತೀರ್ಣ", "ಸಾಗುವಳಿ", "ಹಂಗಾಮು"]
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
            format_score = 1.0 if all(c.get("crop_name") for c in crops) else 0.5
            anchor_score = 1.0 if anchor_matched else 0.4
            bounds_score = 1.0
            val_conf = round(0.50 * format_score + 0.30 * anchor_score + 0.20 * bounds_score, 4)
            norm_val = "; ".join(f"{c['crop_name']} ({c.get('irrigated_area', '0.00.00')} irr, {c.get('unirrigated_area', '0.00.00')} unirr)" if 'irrigated_area' in c else f"{c['crop_name']} ({c.get('cultivated_acres') or 0}A {c.get('cultivated_guntas') or 0}G)" for c in crops)
            raw_text = "; ".join(c.get("raw", c["crop_name"]) for c in crops)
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
