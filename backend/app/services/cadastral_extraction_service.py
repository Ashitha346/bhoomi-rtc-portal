import re
from typing import List, Dict, Any, Optional, Tuple

import cv2
import numpy as np
from shapely.geometry import Polygon, Point
from shapely.validation import explain_validity

from backend.app.services.image_preprocessing import (
    check_readability,
    correct_orientation,
    enhance_contrast,
    _normalize_illumination_and_watermark,
    _enhance_faded_kannada,
    _sharpen_text,
)
from backend.app.services.extraction_service import _get_bbox_rect, _normalize_digits

# Cadastral confidence threshold matching user spec (50%)
CADASTRAL_REVIEW_THRESHOLD = 0.50

CADASTRAL_MANDATORY_FIELD_KEYS = {
    "cadastral_location",
    "survey_numbers",
    "boundaries_geometry",
    "map_extent_area",
    "geo_features",
    "orientation_scale",
}


def preprocess_cadastral_map(image: np.ndarray, language: str = "ka+en") -> Tuple[np.ndarray, Dict[str, Any]]:
    """Preprocess scanned/photographed cadastral maps while preserving fine boundary lines and annotations.

    Unlike RTC form preprocessing, avoids table-line suppression and avoids harsh binary thresholding
    so parcel boundaries, curved streams, north arrows, and small handwritten survey labels remain intact.
    """
    metrics = check_readability(image)
    applied: List[str] = []
    processed = image.copy()

    # Coarse 90/180/270 orientation fix if map was scanned sideways/upside down
    processed, ori_angle = correct_orientation(processed)
    metrics["orientation_corrected_deg"] = ori_angle
    if ori_angle != 0:
        applied.append(f"orientation_{ori_angle}")

    h, w = processed.shape[:2]
    max_dim = max(h, w)
    if max_dim < 1400:
        target_max = min(2400, max(1600, int(round(max_dim * 1.6))))
        scale = target_max / max_dim
        processed = cv2.resize(
            processed,
            (int(round(w * scale)), int(round(h * scale))),
            interpolation=cv2.INTER_CUBIC,
        )
        applied.append("upscale_cubic")
    elif max_dim > 3400:
        scale = 3200.0 / max_dim
        processed = cv2.resize(
            processed,
            (int(round(w * scale)), int(round(h * scale))),
            interpolation=cv2.INTER_AREA,
        )
        applied.append("downscale_area")

    if metrics["bg_noise_estimate"] >= 3.8:
        processed = cv2.fastNlMeansDenoisingColored(processed, None, 4, 4, 7, 17)
        applied.append("gentle_nlm_denoise")

    if metrics["has_watermark_or_stamp"] or metrics["has_uneven_illumination"]:
        processed = _normalize_illumination_and_watermark(
            processed, suppress_watermark=metrics["has_watermark_or_stamp"]
        )
        applied.append("illumination_norm")
    elif metrics["is_faded"]:
        processed = _enhance_faded_kannada(processed)
        applied.append("faded_map_enhance")
    elif metrics["contrast_score"] < 42.0:
        processed = enhance_contrast(processed, clip_limit=1.6)
        applied.append("clahe_contrast")

    if metrics["is_blurry"] or metrics["is_low_res"]:
        processed = _sharpen_text(processed, amount=0.35)
        applied.append("unsharp_mask")

    metrics["preprocessing_applied"] = applied or ["clean_map_bypass"]
    return processed, metrics


def _poly_iou(p1: Polygon, p2: Polygon) -> float:
    """Compute polygon intersection-over-union safely."""
    try:
        inter = p1.intersection(p2).area
        union = p1.union(p2).area
        return float(inter / union) if union > 0 else 0.0
    except Exception:
        return 0.0


def _perimeter_ink_support(poly: Polygon, bw_mask: np.ndarray) -> float:
    """Measure what fraction of a polygon's perimeter is directly backed by dark boundary ink."""
    coords = list(poly.exterior.coords)
    if len(coords) < 2:
        return 0.0
    h, w = bw_mask.shape[:2]
    dilated = cv2.dilate(bw_mask, np.ones((5, 5), np.uint8), iterations=1)
    hits = 0
    total = 0
    for i in range(len(coords) - 1):
        x1, y1 = coords[i]
        x2, y2 = coords[i + 1]
        dist = max(1, int(np.hypot(x2 - x1, y2 - y1) / 4))
        for step in range(dist + 1):
            t = step / max(1, dist)
            px = int(round(x1 + t * (x2 - x1)))
            py = int(round(y1 + t * (y2 - y1)))
            if 0 <= px < w and 0 <= py < h:
                total += 1
                if dilated[py, px] > 0:
                    hits += 1
    return float(hits / max(1, total))


def extract_parcel_geometries(image: np.ndarray) -> Dict[str, Any]:
    """Vectorize closed parcel boundaries from a cadastral map image using OpenCV + Shapely validation.

    Returns extracted parcel dicts (image-space Shapely polygons, GeoJSON in Leaflet CRS.Simple coordinates,
    WKT, geometry confidence, validation notes) along with an overall boundary extraction status.
    """
    if image is None or image.size == 0:
        return {
            "parcels": [],
            "boundary_extraction_status": "UNRELIABLE",
            "geometry_confidence": 0.0,
            "warnings": ["Empty map image provided for boundary extraction."],
        }

    h, w = image.shape[:2]
    page_area = float(h * w)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)

    # Combine adaptive line threshold and Canny edges to handle faded/scanned boundaries
    adap = cv2.adaptiveThreshold(
        blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 35, 9
    )
    edges = cv2.Canny(blurred, 50, 140)
    combined = cv2.bitwise_or(adap, edges)

    # Close minor 1-3px breaks in scanned lines without merging separate parcels
    closed = cv2.morphologyEx(combined, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=2)
    contours, hierarchy = cv2.findContours(closed, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)

    if not contours:
        return {
            "parcels": [],
            "boundary_extraction_status": "UNRELIABLE",
            "geometry_confidence": 0.0,
            "warnings": ["No closed boundary contours detected in the uploaded map."],
        }

    min_area = max(3000.0, 0.004 * page_area)
    max_area = 0.85 * page_area

    raw_candidates: List[Dict[str, Any]] = []
    hier = hierarchy[0] if hierarchy is not None else []

    for idx, cnt in enumerate(contours):
        area = float(cv2.contourArea(cnt))
        if area < min_area or area > max_area:
            continue

        peri = float(cv2.arcLength(cnt, True))
        if peri <= 0:
            continue

        # Simplify contour vertices into clean parcel polygon
        epsilon = max(2.5, 0.006 * peri)
        approx = cv2.approxPolyDP(cnt, epsilon, True)
        pts = approx.reshape(-1, 2).astype(float).tolist()
        if len(pts) < 3:
            continue

        pts_closed = pts + [pts[0]]
        poly = Polygon(pts_closed)
        raw_valid = poly.is_valid
        notes: List[str] = []
        penalty = 0.0

        if not raw_valid:
            notes.append(f"Initial ring issue: {explain_validity(poly)}")
            repaired = poly.buffer(0)
            if repaired.geom_type == "MultiPolygon":
                repaired = max(repaired.geoms, key=lambda g: g.area)
            if repaired.geom_type == "Polygon" and repaired.is_valid and repaired.area >= min_area:
                poly = repaired
                penalty += 0.15
                notes.append("Self-intersection repaired via buffer(0)")
            else:
                notes.append("Invalid non-repairable polygon skipped")
                continue

        if poly.is_empty or poly.area < min_area:
            continue

        convex_area = max(1.0, float(poly.convex_hull.area))
        solidity = float(poly.area / convex_area)
        if solidity < 0.30:
            # Extremely jagged tree/text cluster rather than a land parcel
            continue

        ink_support = _perimeter_ink_support(poly, closed)
        if ink_support < 0.45:
            # Spurious low-contrast contour without actual drawn boundary ink
            continue

        vertex_cnt = max(0, len(poly.exterior.coords) - 1)
        vertex_score = 1.0 if 3 <= vertex_cnt <= 24 else 0.70

        geom_conf = max(
            0.0,
            min(
                1.0,
                (0.35 if raw_valid else 0.15)
                + 0.25 * min(1.0, solidity)
                + 0.30 * min(1.0, ink_support)
                + 0.10 * vertex_score
                - penalty,
            ),
        )

        # Track hierarchy parent/child index for shell filtering
        has_child = bool(len(hier) > idx and hier[idx][2] != -1)
        raw_candidates.append(
            {
                "idx": idx,
                "poly": poly,
                "raw_valid": raw_valid,
                "geometry_confidence": round(geom_conf, 4),
                "solidity": round(solidity, 4),
                "ink_support": round(ink_support, 4),
                "has_child": has_child,
                "notes": notes,
            }
        )

    # Filter out outer village boundary/frame shells that enclose >= 2 distinct child parcel polygons
    filtered: List[Dict[str, Any]] = []
    for cand in raw_candidates:
        poly_c = cand["poly"]
        enclosed_count = sum(
            1
            for other in raw_candidates
            if other is not cand
            and other["poly"].area < poly_c.area * 0.85
            and poly_c.contains(other["poly"].representative_point())
        )
        if enclosed_count >= 2:
            continue
        filtered.append(cand)

    # Deduplicate thick-border inner/outer rings (IoU > 0.82), keeping the higher-confidence ring
    filtered.sort(key=lambda c: (c["geometry_confidence"], c["poly"].area), reverse=True)
    deduped: List[Dict[str, Any]] = []
    for cand in filtered:
        if any(_poly_iou(cand["poly"], kept["poly"]) > 0.82 for kept in deduped):
            continue
        deduped.append(cand)

    # Order top-to-bottom, left-to-right deterministically
    deduped.sort(key=lambda c: (round(c["poly"].centroid.y / 60.0), c["poly"].centroid.x))

    parcels_out: List[Dict[str, Any]] = []
    for i, item in enumerate(deduped, 1):
        poly: Polygon = item["poly"]
        minx, miny, maxx, maxy = poly.bounds
        cx, cy = poly.centroid.x, poly.centroid.y

        # GeoJSON coordinates use Leaflet CRS.Simple [lng=x, lat=h-y] so overlays match image orientation
        geojson_ring = [[round(float(px), 2), round(float(h - py), 2)] for px, py in poly.exterior.coords]
        geometry_geojson = {"type": "Polygon", "coordinates": [geojson_ring]}

        parcels_out.append(
            {
                "parcel_index": i,
                "poly": poly,
                "pixel_area": round(float(poly.area), 2),
                "perimeter_px": round(float(poly.length), 2),
                "geometry_geojson": geometry_geojson,
                "geometry_wkt": poly.wkt,
                "centroid": [round(float(cx), 2), round(float(cy), 2)],
                "centroid_leaflet": [round(float(h - cy), 2), round(float(cx), 2)],
                "bbox": [round(float(minx), 2), round(float(miny), 2), round(float(maxx), 2), round(float(maxy), 2)],
                "geometry_confidence": item["geometry_confidence"],
                "is_valid_geometry": bool(poly.is_valid),
                "validation_notes": "; ".join(item["notes"]) if item["notes"] else "Valid closed polygon",
            }
        )

    warnings: List[str] = []
    if not parcels_out:
        status = "UNRELIABLE"
        avg_geom_conf = 0.0
        warnings.append("Parcel boundaries could not be reliably vectorized; review or digitize manually.")
    else:
        avg_geom_conf = round(float(np.mean([p["geometry_confidence"] for p in parcels_out])), 4)
        valid_ratio = sum(1 for p in parcels_out if p["geometry_confidence"] >= CADASTRAL_REVIEW_THRESHOLD) / len(parcels_out)
        if avg_geom_conf >= CADASTRAL_REVIEW_THRESHOLD and valid_ratio >= 0.6:
            status = "EXTRACTED"
        else:
            status = "PARTIAL"
            warnings.append("Some parcel boundaries had low geometric confidence and require human review.")

    return {
        "parcels": parcels_out,
        "boundary_extraction_status": status,
        "geometry_confidence": avg_geom_conf,
        "warnings": warnings,
    }


def _detect_north_arrow(image: np.ndarray, tokens: List[Dict[str, Any]]) -> Tuple[bool, Optional[float], Optional[Dict[str, Any]]]:
    """Detect North direction annotation ('N' / 'North' / 'ಉತ್ತರ') and corner arrow marker."""
    for t in tokens:
        txt = t.get("text", "").strip()
        if re.fullmatch(r"N|NORTH|ಉತ್ತರ|N\s*↑|↑\s*N", txt, re.IGNORECASE) or re.search(
            r"\b(?:NORTH|ಉತ್ತರ)\b", txt, re.IGNORECASE
        ):
            return True, 0.0, t

    # Fallback: check top corners for tall upward arrow/triangle contour near an 'N' label
    h, w = image.shape[:2]
    for t in tokens:
        txt = t.get("text", "").strip()
        if txt.upper() == "N":
            x1, y1, x2, y2 = _get_bbox_rect(t.get("bbox"))
            if y1 < h * 0.30 and (x1 > w * 0.70 or x2 < w * 0.30):
                return True, 0.0, t
    return False, None, None


class CadastralExtractor:
    """Combines CV boundary geometries with bilingual OCR tokens to extract cadastral map entities."""

    def __init__(self, page_ocr_results: List[Dict[str, Any]], cv_result: Dict[str, Any], image: np.ndarray):
        self.pages = page_ocr_results
        self.cv_result = cv_result
        self.image = image
        self.h, self.w = image.shape[:2]
        self.all_tokens: List[Dict[str, Any]] = []
        for p in page_ocr_results:
            pno = p.get("page_number", 1)
            for box in p.get("bounding_boxes", []):
                tok = dict(box)
                tok["page_number"] = pno
                self.all_tokens.append(tok)

    def _extract_location(self) -> Dict[str, Optional[str]]:
        district = taluk = hobli = village = None
        loc_tokens: List[Dict[str, Any]] = []
        patterns = [
            ("district", r"(?:district|ಜಿಲ್ಲೆ)\s*[:.\-]\s*([A-Za-z\u0C80-\u0CFF\s]{2,40})"),
            ("taluk", r"(?:taluk|taluka|ತಾಲ್ಲೂಕು|ತಾಲೂಕು)\s*[:.\-]\s*([A-Za-z\u0C80-\u0CFF\s]{2,40})"),
            ("hobli", r"(?:hobli|ಹೋಬಳಿ)\s*[:.\-]\s*([A-Za-z\u0C80-\u0CFF\s]{2,40})"),
            ("village", r"(?:village|ಗ್ರಾಮ)\s*[:.\-]\s*([A-Za-z\u0C80-\u0CFF\s]{2,40})"),
        ]
        stop_re = re.compile(
            r"\s+(?:district|taluk|taluka|hobli|village|scale|north|ಜಿಲ್ಲೆ|ತಾಲ್ಲೂಕು|ತಾಲೂಕು|ಹೋಬಳಿ|ಗ್ರಾಮ)\b",
            re.IGNORECASE,
        )
        loc_values: Dict[str, Optional[str]] = {"district": None, "taluk": None, "hobli": None, "village": None}
        for t in self.all_tokens:
            txt = t.get("text", "")
            for key, pat in patterns:
                if loc_values[key]:
                    continue
                m = re.search(pat, txt, re.IGNORECASE)
                if m:
                    raw_val = stop_re.split(m.group(1).strip())[0].strip(" ,;:-")
                    if raw_val and len(raw_val) >= 2:
                        loc_values[key] = raw_val
                        loc_tokens.append(t)
        conf = round(float(np.mean([t["confidence"] for t in loc_tokens])), 4) if loc_tokens else 0.0
        return {**loc_values, "ocr_confidence": conf, "tokens": loc_tokens}

    def _extract_scale_and_north(self) -> Dict[str, Any]:
        scale_text = None
        scale_tokens: List[Dict[str, Any]] = []
        for t in self.all_tokens:
            txt = _normalize_digits(t.get("text", ""))
            m = re.search(r"(?:scale|ಪ್ರಮಾಣ|ಸ್ಕೇಲ್)\s*[:.\-]?\s*([0-9:/=\sA-Za-z.-]{3,35})", txt, re.IGNORECASE)
            if m:
                scale_text = m.group(1).strip()
                scale_tokens.append(t)
                break
            m_ratio = re.search(r"\b(1\s*:\s*\d{3,6})\b", txt)
            if m_ratio:
                scale_text = m_ratio.group(1).replace(" ", "")
                scale_tokens.append(t)
                break

        north_detected, north_deg, north_tok = _detect_north_arrow(self.image, self.all_tokens)
        if north_tok:
            scale_tokens.append(north_tok)
        conf = round(float(np.mean([t["confidence"] for t in scale_tokens])), 4) if scale_tokens else 0.0
        return {
            "scale_text": scale_text,
            "north_arrow_detected": north_detected,
            "north_orientation_deg": north_deg,
            "ocr_confidence": conf,
            "tokens": scale_tokens,
        }

    def _extract_geo_features_and_annotations(self) -> Dict[str, Any]:
        roads: List[Dict[str, Any]] = []
        water_bodies: List[Dict[str, Any]] = []
        annotations: List[str] = []
        feat_tokens: List[Dict[str, Any]] = []

        road_kw = ("road", "highway", "pathway", "cart track", "footpath", "street", "ರಸ್ತೆ", "ದಾರಿ", "ಹಾದಿ", "ಕಾಲುದಾರಿ")
        water_kw = ("lake", "tank", "kere", "nala", "river", "stream", "canal", "pond", "well", "ಕೆರೆ", "ಹಳ್ಳ", "ನದಿ", "ಕಾಲುವೆ", "ಬಾವಿ")
        ignore_kw = ("district", "taluk", "hobli", "village", "scale", "cadastral", "map", "north", "ಜಿಲ್ಲೆ", "ತಾಲ್ಲೂಕು", "ತಾಲೂಕು", "ಹೋಬಳಿ", "ಗ್ರಾಮ")

        for t in self.all_tokens:
            txt = t.get("text", "").strip()
            tl = txt.lower()
            x1, y1, x2, y2 = _get_bbox_rect(t.get("bbox"))
            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            point_geojson = {"type": "Point", "coordinates": [round(cx, 2), round(self.h - cy, 2)]}

            if any(k in tl for k in road_kw):
                roads.append({
                    "name": txt,
                    "bbox": t.get("bbox"),
                    "point_geojson": point_geojson,
                    "ocr_confidence": t.get("confidence", 0.0),
                })
                feat_tokens.append(t)
            elif any(k in tl for k in water_kw):
                water_bodies.append({
                    "name": txt,
                    "bbox": t.get("bbox"),
                    "point_geojson": point_geojson,
                    "ocr_confidence": t.get("confidence", 0.0),
                })
                feat_tokens.append(t)
            elif len(txt) >= 3 and not re.fullmatch(r"[\d/.\-*:\s]+", _normalize_digits(txt)) and not any(k in tl for k in ignore_kw):
                annotations.append(txt)

        conf = round(float(np.mean([t["confidence"] for t in feat_tokens])), 4) if feat_tokens else 0.0
        return {
            "roads": roads,
            "water_bodies": water_bodies,
            "annotations": annotations[:30],
            "ocr_confidence": conf,
            "tokens": feat_tokens,
        }

    def _parse_survey_and_area_tokens(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Identify survey/hissa labels and area/extent labels from map OCR tokens."""
        survey_candidates: List[Dict[str, Any]] = []
        area_candidates: List[Dict[str, Any]] = []

        for t in self.all_tokens:
            raw = t.get("text", "").strip()
            norm = _normalize_digits(raw)
            low = norm.lower()

            # Skip scale ratios, dates, headers
            if "scale" in low or re.search(r"\b1\s*:\s*\d{3,6}\b", norm) or re.search(r"\d{2}/\d{2}/\d{4}", norm):
                continue

            # Explicit area patterns inside parcels (e.g. "2A 15G", "1.20 Ac", "3-18", "2.15 Ha", "೨ ಎಕರೆ")
            m_area = re.search(
                r"(?:(\d+(?:\.\d+)?)\s*(?:acres?|ac\.?|ಎಕರೆ)[,\s]*(?:(\d+(?:\.\d+)?)\s*(?:guntas?|gu\.?|ಗುಂಟೆ))?|"
                r"(\d+)\s*-\s*(\d{1,2})\b|"
                r"(\d+\.\d{2})\s*(?:ac|acres|ha|hec)\b)",
                norm,
                re.IGNORECASE,
            )
            if m_area and not re.search(r"(?:sy|survey|hissa|ಸರ್ವೆ|ನಂ)", low):
                acres = guntas = None
                if m_area.group(1):
                    acres = float(m_area.group(1))
                    guntas = float(m_area.group(2)) if m_area.group(2) else 0.0
                elif m_area.group(3):
                    acres = float(m_area.group(3))
                    guntas = float(m_area.group(4))
                elif m_area.group(5):
                    acres = float(m_area.group(5))
                    guntas = 0.0
                x1, y1, x2, y2 = _get_bbox_rect(t.get("bbox"))
                area_candidates.append({
                    "token": t,
                    "text": raw,
                    "acres": acres,
                    "guntas": guntas,
                    "cx": (x1 + x2) / 2.0,
                    "cy": (y1 + y2) / 2.0,
                })
                continue

            # Explicit or standalone survey / hissa pattern (e.g. "27/*/1", "142/3A", "Sy.No. 45", "45")
            m_3 = re.search(r"\b(\d{1,4})\s*/\s*([*0-9A-Za-z]+)\s*/\s*([0-9A-Za-z]+)\b", norm)
            m_2 = re.search(r"(?:sy\.?\s*no\.?|survey\s*no\.?|ಸ\.?\s*ನಂ\.?|ಸರ್ವೆ)?\s*[:.\-]?\s*\b(\d{1,4})\s*/\s*([0-9A-Za-z]{1,4})\b", norm, re.IGNORECASE)
            m_1 = re.fullmatch(r"(?:sy\.?\s*no\.?|survey\s*no\.?|ಸ\.?\s*ನಂ\.?)?\s*[:.\-]?\s*(\d{1,4})", norm, re.IGNORECASE)

            surv = hissa = None
            if m_3:
                surv = m_3.group(1)
                hissa = m_3.group(3)
            elif m_2 and not re.search(r"(?:page|ಪುಟ|1/1|20\d{2})", low):
                surv = m_2.group(1)
                hissa = m_2.group(2)
            elif m_1 and not re.search(r"^(?:19|20)\d{2}$", m_1.group(1)):
                surv = m_1.group(1)

            if surv:
                x1, y1, x2, y2 = _get_bbox_rect(t.get("bbox"))
                survey_candidates.append({
                    "token": t,
                    "survey_number": surv,
                    "hissa_number": hissa,
                    "label_text": raw,
                    "cx": (x1 + x2) / 2.0,
                    "cy": (y1 + y2) / 2.0,
                })

        return survey_candidates, area_candidates

    def extract_all(self) -> Dict[str, Any]:
        """Run complete spatial + OCR extraction and return persisted structures, GeoJSON, and review fields."""
        loc = self._extract_location()
        ori_scale = self._extract_scale_and_north()
        geo_feats = self._extract_geo_features_and_annotations()
        survey_cands, area_cands = self._parse_survey_and_area_tokens()

        cv_parcels = self.cv_result.get("parcels", [])
        used_surveys = set()
        used_areas = set()
        final_parcels: List[Dict[str, Any]] = []

        for p in cv_parcels:
            poly: Polygon = p["poly"]
            matched_survey = None
            best_dist = 999999.0
            best_s_idx = None

            # Point-in-polygon assignment first; tiny edge tolerance (<= 22px) second
            for s_idx, sc in enumerate(survey_cands):
                if s_idx in used_surveys:
                    continue
                pt = Point(sc["cx"], sc["cy"])
                if poly.contains(pt):
                    matched_survey = sc
                    best_s_idx = s_idx
                    best_dist = 0.0
                    break
                d = poly.distance(pt)
                if d <= 22.0 and d < best_dist:
                    matched_survey = sc
                    best_s_idx = s_idx
                    best_dist = d

            if best_s_idx is not None:
                used_surveys.add(best_s_idx)

            matched_area = None
            best_a_dist = 999999.0
            best_a_idx = None
            for a_idx, ac in enumerate(area_cands):
                if a_idx in used_areas:
                    continue
                pt = Point(ac["cx"], ac["cy"])
                if poly.contains(pt):
                    matched_area = ac
                    best_a_idx = a_idx
                    best_a_dist = 0.0
                    break
                d = poly.distance(pt)
                if d <= 20.0 and d < best_a_dist:
                    matched_area = ac
                    best_a_idx = a_idx
                    best_a_dist = d

            if best_a_idx is not None:
                used_areas.add(best_a_idx)

            ocr_conf = matched_survey["token"].get("confidence", 0.0) if matched_survey else 0.0
            if matched_area and matched_area["token"].get("confidence", 0.0) > 0:
                ocr_conf = round((ocr_conf + matched_area["token"]["confidence"]) / (2.0 if matched_survey else 1.0), 4)

            # Determine nearby geographical features within 80px of boundary
            adjacent: List[str] = []
            for rd in geo_feats["roads"]:
                rx1, ry1, rx2, ry2 = _get_bbox_rect(rd.get("bbox"))
                if poly.distance(Point((rx1 + rx2) / 2.0, (ry1 + ry2) / 2.0)) <= 90.0:
                    adjacent.append(f"Road: {rd['name']}")
            for wb in geo_feats["water_bodies"]:
                wx1, wy1, wx2, wy2 = _get_bbox_rect(wb.get("bbox"))
                if poly.distance(Point((wx1 + wx2) / 2.0, (wy1 + wy2) / 2.0)) <= 90.0:
                    adjacent.append(f"Water: {wb['name']}")

            geom_conf = p["geometry_confidence"]
            requires_review = (
                not p["is_valid_geometry"]
                or geom_conf < CADASTRAL_REVIEW_THRESHOLD
                or (matched_survey is None)
                or (ocr_conf < CADASTRAL_REVIEW_THRESHOLD)
            )
            notes = p["validation_notes"]
            if matched_survey is None:
                notes = f"{notes}; Survey number label missing inside parcel"

            final_parcels.append({
                "parcel_index": p["parcel_index"],
                "survey_number": matched_survey["survey_number"] if matched_survey else None,
                "hissa_number": matched_survey["hissa_number"] if matched_survey else None,
                "label_text": matched_survey["label_text"] if matched_survey else None,
                "area_text": matched_area["text"] if matched_area else None,
                "area_acres": matched_area["acres"] if matched_area else None,
                "area_guntas": matched_area["guntas"] if matched_area else None,
                "pixel_area": p["pixel_area"],
                "perimeter_px": p["perimeter_px"],
                "geometry_geojson": p["geometry_geojson"],
                "geometry_wkt": p["geometry_wkt"],
                "centroid": p["centroid"],
                "bbox": p["bbox"],
                "ocr_confidence": round(float(ocr_conf), 4),
                "geometry_confidence": round(float(geom_conf), 4),
                "is_valid_geometry": p["is_valid_geometry"],
                "validation_notes": notes,
                "requires_human_review": requires_review,
                "is_verified": False,
                "adjacent_features": adjacent,
            })

        # Preserve OCR-detected survey labels whose parcel boundaries were unreliable / unextracted
        next_idx = len(final_parcels) + 1
        for s_idx, sc in enumerate(survey_cands):
            if s_idx in used_surveys:
                continue
            final_parcels.append({
                "parcel_index": next_idx,
                "survey_number": sc["survey_number"],
                "hissa_number": sc["hissa_number"],
                "label_text": sc["label_text"],
                "area_text": None,
                "area_acres": None,
                "area_guntas": None,
                "pixel_area": None,
                "perimeter_px": None,
                "geometry_geojson": None,
                "geometry_wkt": None,
                "centroid": [round(sc["cx"], 2), round(sc["cy"], 2)],
                "bbox": sc["token"].get("bbox"),
                "ocr_confidence": round(float(sc["token"].get("confidence", 0.0)), 4),
                "geometry_confidence": 0.0,
                "is_valid_geometry": False,
                "validation_notes": "Boundary polygon not reliably extracted around OCR label",
                "requires_human_review": True,
                "is_verified": False,
                "adjacent_features": [],
            })
            next_idx += 1

        # Build GeoJSON FeatureCollection in CRS.Simple image space
        features: List[Dict[str, Any]] = []
        for p in final_parcels:
            if p["geometry_geojson"]:
                features.append({
                    "type": "Feature",
                    "geometry": p["geometry_geojson"],
                    "properties": {
                        "feature_type": "parcel",
                        "parcel_index": p["parcel_index"],
                        "survey_number": p["survey_number"],
                        "hissa_number": p["hissa_number"],
                        "label_text": p["label_text"],
                        "area_text": p["area_text"],
                        "ocr_confidence": p["ocr_confidence"],
                        "geometry_confidence": p["geometry_confidence"],
                        "is_valid_geometry": p["is_valid_geometry"],
                        "requires_human_review": p["requires_human_review"],
                    },
                })
        for rd in geo_feats["roads"]:
            features.append({
                "type": "Feature",
                "geometry": rd["point_geojson"],
                "properties": {"feature_type": "road", "name": rd["name"], "ocr_confidence": rd["ocr_confidence"]},
            })
        for wb in geo_feats["water_bodies"]:
            features.append({
                "type": "Feature",
                "geometry": wb["point_geojson"],
                "properties": {"feature_type": "water_body", "name": wb["name"], "ocr_confidence": wb["ocr_confidence"]},
            })

        geojson_fc = {
            "type": "FeatureCollection",
            "crs": {"type": "name", "properties": {"name": "IMAGE_LOCAL"}},
            "bounds": [[0, 0], [self.h, self.w]],
            "features": features,
        }

        page_ocr_confs = [p.get("overall_confidence", 0.0) for p in self.pages if p.get("overall_confidence", 0.0) > 0]
        overall_ocr_conf = round(float(np.mean(page_ocr_confs)), 4) if page_ocr_confs else 0.0
        geom_conf = float(self.cv_result.get("geometry_confidence", 0.0))
        overall_accuracy = round(0.55 * overall_ocr_conf + 0.45 * geom_conf, 4)

        warnings = list(self.cv_result.get("warnings", []))
        if overall_accuracy < CADASTRAL_REVIEW_THRESHOLD:
            warnings.append(f"Overall extraction accuracy ({overall_accuracy*100:.1f}%) is below the 50% threshold; human review required.")

        # Format the 6 verification DocumentField groups
        loc_parts = [
            f"District: {loc['district']}" if loc["district"] else None,
            f"Taluk: {loc['taluk']}" if loc["taluk"] else None,
            f"Hobli: {loc['hobli']}" if loc["hobli"] else None,
            f"Village: {loc['village']}" if loc["village"] else None,
        ]
        loc_norm = ", ".join(filter(None, loc_parts)) or None

        survey_strs = [
            f"{p['survey_number']}/{p['hissa_number']}" if p["hissa_number"] else p["survey_number"]
            for p in final_parcels
            if p["survey_number"]
        ]
        survey_norm = ", ".join(survey_strs) or None
        survey_ocr_conf = round(
            float(np.mean([sc["token"].get("confidence", 0.0) for sc in survey_cands])), 4
        ) if survey_cands else 0.0

        area_strs = [
            f"Sy.{p['survey_number'] or p['parcel_index']}: {p['area_text']}"
            for p in final_parcels
            if p["area_text"]
        ]
        area_norm = "; ".join(area_strs) or None
        area_ocr_conf = round(
            float(np.mean([ac["token"].get("confidence", 0.0) for ac in area_cands])), 4
        ) if area_cands else 0.0

        valid_poly_cnt = sum(1 for p in final_parcels if p["geometry_geojson"] and p["is_valid_geometry"])
        boundary_norm = (
            f"{valid_poly_cnt} valid parcel boundaries ({self.cv_result.get('boundary_extraction_status')})"
            if final_parcels
            else None
        )

        geo_items = [f"Road: {r['name']}" for r in geo_feats["roads"]] + [f"Water: {w['name']}" for w in geo_feats["water_bodies"]]
        geo_norm = "; ".join(geo_items) or None

        ori_parts = [
            f"North: {'Detected (0°)' if ori_scale['north_arrow_detected'] else 'Not detected'}",
            f"Scale: {ori_scale['scale_text']}" if ori_scale["scale_text"] else None,
        ]
        ori_norm = ", ".join(filter(None, ori_parts)) if (ori_scale["north_arrow_detected"] or ori_scale["scale_text"]) else None

        fields = {
            "cadastral_location": {
                "field_key": "cadastral_location",
                "extracted_value": loc_norm,
                "normalized_value": loc_norm,
                "ocr_confidence": loc["ocr_confidence"],
                "validation_confidence": 1.0 if loc["village"] else (0.6 if loc_norm else 0.0),
                "requires_human_review": (loc["ocr_confidence"] < CADASTRAL_REVIEW_THRESHOLD or loc["village"] is None),
                "bbox": loc["tokens"][0].get("bbox") if loc["tokens"] else None,
                "page_number": 1,
            },
            "survey_numbers": {
                "field_key": "survey_numbers",
                "extracted_value": survey_norm,
                "normalized_value": survey_norm,
                "ocr_confidence": survey_ocr_conf,
                "validation_confidence": 1.0 if survey_strs else 0.0,
                "requires_human_review": (survey_ocr_conf < CADASTRAL_REVIEW_THRESHOLD or not survey_strs),
                "bbox": survey_cands[0]["token"].get("bbox") if survey_cands else None,
                "page_number": 1,
            },
            "boundaries_geometry": {
                "field_key": "boundaries_geometry",
                "extracted_value": boundary_norm,
                "normalized_value": boundary_norm,
                "ocr_confidence": geom_conf,
                "validation_confidence": geom_conf,
                "requires_human_review": (geom_conf < CADASTRAL_REVIEW_THRESHOLD or valid_poly_cnt == 0),
                "bbox": final_parcels[0]["bbox"] if final_parcels else None,
                "page_number": 1,
            },
            "map_extent_area": {
                "field_key": "map_extent_area",
                "extracted_value": area_norm,
                "normalized_value": area_norm,
                "ocr_confidence": area_ocr_conf,
                "validation_confidence": 0.9 if area_strs else 0.4,
                "requires_human_review": (area_ocr_conf < CADASTRAL_REVIEW_THRESHOLD),
                "bbox": area_cands[0]["token"].get("bbox") if area_cands else None,
                "page_number": 1,
            },
            "geo_features": {
                "field_key": "geo_features",
                "extracted_value": geo_norm,
                "normalized_value": geo_norm,
                "ocr_confidence": geo_feats["ocr_confidence"],
                "validation_confidence": 0.9 if geo_items else 0.5,
                "requires_human_review": (bool(geo_items) and geo_feats["ocr_confidence"] < CADASTRAL_REVIEW_THRESHOLD),
                "bbox": geo_feats["tokens"][0].get("bbox") if geo_feats["tokens"] else None,
                "page_number": 1,
            },
            "orientation_scale": {
                "field_key": "orientation_scale",
                "extracted_value": ori_norm,
                "normalized_value": ori_norm,
                "ocr_confidence": ori_scale["ocr_confidence"],
                "validation_confidence": 0.9 if ori_scale["scale_text"] else (0.7 if ori_scale["north_arrow_detected"] else 0.3),
                "requires_human_review": (ori_scale["ocr_confidence"] < CADASTRAL_REVIEW_THRESHOLD or not ori_norm),
                "bbox": ori_scale["tokens"][0].get("bbox") if ori_scale["tokens"] else None,
                "page_number": 1,
            },
        }

        return {
            "map_metadata": {
                "district": loc["district"],
                "taluk": loc["taluk"],
                "hobli": loc["hobli"],
                "village": loc["village"],
                "scale_text": ori_scale["scale_text"],
                "north_arrow_detected": ori_scale["north_arrow_detected"],
                "north_orientation_deg": ori_scale["north_orientation_deg"],
                "image_width": self.w,
                "image_height": self.h,
                "parcel_count": len(final_parcels),
                "overall_confidence": overall_accuracy,
                "ocr_confidence": overall_ocr_conf,
                "geometry_confidence": geom_conf,
                "boundary_extraction_status": self.cv_result.get("boundary_extraction_status", "UNRELIABLE"),
                "geojson_feature_collection": geojson_fc,
                "roads": geo_feats["roads"],
                "water_bodies": geo_feats["water_bodies"],
                "annotations": geo_feats["annotations"],
                "warnings": warnings,
            },
            "parcels": final_parcels,
            "fields": fields,
        }
