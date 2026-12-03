import difflib
import re
from typing import Dict, Any, Optional, List, Tuple

from backend.app.models.document import Document
from backend.app.models.rtc_record import RTCRecord
from backend.app.models.cadastral_map import CadastralMap, CadastralParcel
from backend.app.services.extraction_service import _normalize_digits


def _norm_text(val: Optional[str]) -> str:
    if not val:
        return ""
    return re.sub(r"\s+", " ", val.strip().lower())


def _norm_survey_part(val: Optional[str]) -> str:
    if not val:
        return ""
    s = _normalize_digits(val).strip().upper()
    s = re.sub(r"^(?:SY\.?\s*NO\.?|SURVEY\s*NO\.?|ಸ\.?\s*ನಂ\.?)\s*", "", s)
    return re.sub(r"\s+", "", s)


def _location_matches(a: Optional[str], b: Optional[str]) -> Optional[bool]:
    """Compare two location names. Returns None if either is missing, True if compatible, False if mismatched."""
    na, nb = _norm_text(a), _norm_text(b)
    if not na or not nb:
        return None
    if na == nb or na in nb or nb in na:
        return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= 0.78


def _to_guntas(acres: Optional[float], guntas: Optional[float]) -> Optional[float]:
    if acres is None and guntas is None:
        return None
    return float(acres or 0.0) * 40.0 + float(guntas or 0.0)


def compare_rtc_and_cadastral_map(
    rtc_doc: Document,
    rtc: RTCRecord,
    cadastral_doc: Document,
    cmap: CadastralMap,
) -> Dict[str, Any]:
    """Compare an RTC land record against a Cadastral Map using strict village/jurisdiction and survey rules.

    Never assumes two records match solely on survey number when village or taluk differs.
    """
    mismatches: List[str] = []
    warnings: List[str] = []

    village_chk = _location_matches(rtc.village, cmap.village)
    taluk_chk = _location_matches(rtc.taluk, cmap.taluk)
    hobli_chk = _location_matches(rtc.hobli, cmap.hobli)

    if village_chk is False:
        mismatches.append(
            f"Village mismatch: RTC is '{rtc.village}' whereas Cadastral Map is '{cmap.village}'."
        )
    elif village_chk is None:
        warnings.append("Village name missing on one document; jurisdiction cannot be fully confirmed.")

    if taluk_chk is False:
        mismatches.append(f"Taluk mismatch: RTC is '{rtc.taluk}' whereas Cadastral Map is '{cmap.taluk}'.")

    if hobli_chk is False:
        mismatches.append(f"Hobli mismatch: RTC is '{rtc.hobli}' whereas Cadastral Map is '{cmap.hobli}'.")

    rtc_survey = _norm_survey_part(rtc.survey_number)
    rtc_hissa = _norm_survey_part(rtc.hissa_number)

    rtc_owners = [o.owner_name for o in (rtc.owners or [])]
    rtc_total_guntas = _to_guntas(
        float(rtc.total_acres) if rtc.total_acres is not None else None,
        float(rtc.total_guntas) if rtc.total_guntas is not None else None,
    )

    # Reject matching immediately when administrative jurisdiction conflicts
    if village_chk is False or taluk_chk is False:
        return {
            "rtc_document_id": rtc_doc.id,
            "cadastral_document_id": cadastral_doc.id,
            "match_status": "LOCATION_MISMATCH",
            "match_confidence": 0.0,
            "matched_parcel_id": None,
            "matched_parcel_index": None,
            "matched_parcel_geojson": None,
            "rtc_summary": {
                "survey_number": rtc.survey_number,
                "hissa_number": rtc.hissa_number,
                "village": rtc.village,
                "hobli": rtc.hobli,
                "taluk": rtc.taluk,
                "total_acres": float(rtc.total_acres) if rtc.total_acres is not None else None,
                "total_guntas": float(rtc.total_guntas) if rtc.total_guntas is not None else None,
                "owners": rtc_owners,
            },
            "cadastral_summary": {
                "village": cmap.village,
                "hobli": cmap.hobli,
                "taluk": cmap.taluk,
                "district": cmap.district,
                "parcel_count": cmap.parcel_count,
            },
            "mismatches": mismatches,
            "warnings": warnings,
        }

    # Find matching parcel by Survey Number (and prefer Hissa Number if both exist)
    best_parcel: Optional[CadastralParcel] = None
    best_score = -1.0
    hissa_matched = False

    for p in cmap.parcels:
        p_surv = _norm_survey_part(p.survey_number)
        p_hissa = _norm_survey_part(p.hissa_number)
        if not p_surv or not rtc_survey:
            continue
        if p_surv != rtc_survey:
            continue

        score = 0.60
        this_hissa_ok = False
        if rtc_hissa and p_hissa:
            if rtc_hissa == p_hissa:
                score += 0.30
                this_hissa_ok = True
            else:
                score -= 0.15
        elif not rtc_hissa and not p_hissa:
            score += 0.20
            this_hissa_ok = True

        if p.geometry_geojson and p.is_valid_geometry:
            score += 0.10

        if score > best_score:
            best_score = score
            best_parcel = p
            hissa_matched = this_hissa_ok

    if not best_parcel:
        mismatches.append(
            f"Survey number '{rtc.survey_number or 'N/A'}' not found among extracted parcels on cadastral map."
        )
        return {
            "rtc_document_id": rtc_doc.id,
            "cadastral_document_id": cadastral_doc.id,
            "match_status": "NO_RELIABLE_MATCH",
            "match_confidence": 0.0,
            "matched_parcel_id": None,
            "matched_parcel_index": None,
            "matched_parcel_geojson": None,
            "rtc_summary": {
                "survey_number": rtc.survey_number,
                "hissa_number": rtc.hissa_number,
                "village": rtc.village,
                "hobli": rtc.hobli,
                "taluk": rtc.taluk,
                "total_acres": float(rtc.total_acres) if rtc.total_acres is not None else None,
                "total_guntas": float(rtc.total_guntas) if rtc.total_guntas is not None else None,
                "owners": rtc_owners,
            },
            "cadastral_summary": {
                "village": cmap.village,
                "hobli": cmap.hobli,
                "taluk": cmap.taluk,
                "district": cmap.district,
                "parcel_count": cmap.parcel_count,
            },
            "mismatches": mismatches,
            "warnings": warnings,
        }

    # Check Hissa mismatch
    if rtc_hissa and _norm_survey_part(best_parcel.hissa_number) and not hissa_matched:
        mismatches.append(
            f"Hissa mismatch for Survey {rtc.survey_number}: RTC has '{rtc.hissa_number}' while Map parcel has '{best_parcel.hissa_number}'."
        )
    elif rtc_hissa and not best_parcel.hissa_number:
        warnings.append(f"Map parcel shows Survey {best_parcel.survey_number} without explicit Hissa '{rtc.hissa_number}'.")

    # Check Extent mismatch if both present
    parcel_guntas = _to_guntas(
        float(best_parcel.area_acres) if best_parcel.area_acres is not None else None,
        float(best_parcel.area_guntas) if best_parcel.area_guntas is not None else None,
    )
    if rtc_total_guntas is not None and parcel_guntas is not None:
        diff = abs(rtc_total_guntas - parcel_guntas)
        if diff > 2.0:
            mismatches.append(
                f"Extent mismatch: RTC states {rtc.total_acres or 0}A {rtc.total_guntas or 0}G "
                f"whereas Map parcel states {best_parcel.area_acres or 0}A {best_parcel.area_guntas or 0}G."
            )
    elif parcel_guntas is None:
        warnings.append("Cadastral parcel area/extent label was not detected on the map for numeric extent comparison.")

    if not best_parcel.geometry_geojson or not best_parcel.is_valid_geometry:
        warnings.append("Matched parcel does not have a reliably validated boundary polygon on the map.")

    # Compute match confidence
    conf = 0.0
    if village_chk is True:
        conf += 0.35
    elif village_chk is None:
        conf += 0.15
    if taluk_chk is True:
        conf += 0.10
    conf += 0.30  # survey match
    if hissa_matched:
        conf += 0.15
    if best_parcel.geometry_geojson and best_parcel.is_valid_geometry:
        conf += 0.10
    conf = round(min(1.0, conf), 4)

    if mismatches:
        match_status = "PARTIAL_MISMATCH"
    elif village_chk is None:
        match_status = "PARTIAL_MISMATCH"
    else:
        match_status = "MATCHED"

    return {
        "rtc_document_id": rtc_doc.id,
        "cadastral_document_id": cadastral_doc.id,
        "match_status": match_status,
        "match_confidence": conf,
        "matched_parcel_id": best_parcel.id,
        "matched_parcel_index": best_parcel.parcel_index,
        "matched_parcel_geojson": best_parcel.geometry_geojson,
        "rtc_summary": {
            "survey_number": rtc.survey_number,
            "hissa_number": rtc.hissa_number,
            "village": rtc.village,
            "hobli": rtc.hobli,
            "taluk": rtc.taluk,
            "total_acres": float(rtc.total_acres) if rtc.total_acres is not None else None,
            "total_guntas": float(rtc.total_guntas) if rtc.total_guntas is not None else None,
            "owners": rtc_owners,
        },
        "cadastral_summary": {
            "village": cmap.village,
            "hobli": cmap.hobli,
            "taluk": cmap.taluk,
            "district": cmap.district,
            "parcel_count": cmap.parcel_count,
            "matched_parcel": {
                "id": best_parcel.id,
                "parcel_index": best_parcel.parcel_index,
                "survey_number": best_parcel.survey_number,
                "hissa_number": best_parcel.hissa_number,
                "area_text": best_parcel.area_text,
                "area_acres": float(best_parcel.area_acres) if best_parcel.area_acres is not None else None,
                "area_guntas": float(best_parcel.area_guntas) if best_parcel.area_guntas is not None else None,
                "geometry_confidence": best_parcel.geometry_confidence,
                "is_valid_geometry": best_parcel.is_valid_geometry,
            },
        },
        "mismatches": mismatches,
        "warnings": warnings,
    }
