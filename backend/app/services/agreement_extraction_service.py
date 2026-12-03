import difflib
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, joinedload

from backend.app.models.rtc_record import RTCRecord
from backend.app.services.extraction_service import _get_bbox_rect, _normalize_digits

AGREEMENT_REVIEW_THRESHOLD = 0.50

# Exact 14 required fields: 12 e-Stamp Details + 2 Agreement Details
AGREEMENT_ESTAMP_FIELD_KEYS = (
    "certificate_number",
    "certificate_issue_date",
    "account_reference",
    "unique_document_reference",
    "purchased_by",
    "description_of_document",
    "description",
    "consideration_price",
    "seller_name",
    "buyer_name",
    "stamp_duty_paid_by",
    "stamp_duty_amount",
)

AGREEMENT_DETAIL_FIELD_KEYS = (
    "agreement_type",
    "agreement_date",
)

AGREEMENT_MANDATORY_FIELD_KEYS = set(AGREEMENT_ESTAMP_FIELD_KEYS) | set(AGREEMENT_DETAIL_FIELD_KEYS)

_MONTH_NAMES = {
    1: "January",
    2: "February",
    3: "March",
    4: "April",
    5: "May",
    6: "June",
    7: "July",
    8: "August",
    9: "September",
    10: "October",
    11: "November",
    12: "December",
}

_MONTH_ABBR_TO_NUM = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

# Known e-Stamp labels so next-line fallback never accidentally picks another label as a value
_ESTAMP_LABEL_HINTS = (
    "certificate no",
    "certificate issued date",
    "account reference",
    "unique doc",
    "purchased by",
    "description of document",
    "description",
    "consideration price",
    "first party",
    "second party",
    "stamp duty paid by",
    "stamp duty amount",
    "please write or type below",
)


def _clean_text_val(val: Optional[str]) -> Optional[str]:
    if not val:
        return None
    cleaned = re.sub(r"^[\s:;\-–]+", "", val)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" \t\r\n")
    return cleaned or None


def _is_known_label(text: str) -> bool:
    low = re.sub(r"[^a-z\s]", " ", text.lower())
    low = re.sub(r"\s+", " ", low).strip()
    if not low:
        return False
    for hint in _ESTAMP_LABEL_HINTS:
        if hint in low or difflib.SequenceMatcher(None, hint, low).ratio() >= 0.78:
            return True
    return False


def _normalize_estamp_issue_date(raw: Optional[str]) -> Optional[str]:
    """Normalize OCR e-Stamp issue timestamps like '10-N0v201010:50 AM' -> '10-Nov-2010 10:50 AM'."""
    if not raw:
        return None
    s = _normalize_digits(raw).strip()
    s = re.sub(r"\s+", " ", s)
    # Fix '0' OCR'd inside month abbreviations ('N0v' -> 'Nov', '0ct' -> 'Oct')
    s = re.sub(r"(?<=[A-Za-z])0(?=[A-Za-z])", "o", s)
    s = re.sub(r"\b0(?=[A-Za-z]{2})", "O", s)

    m = re.match(
        r"^(\d{1,2})[-/\s]([A-Za-z]{3,9})[-/\s]?((?:19|20)\d{2})(?:\s*(\d{1,2}:\d{2})\s*(AM|PM))?",
        s,
        flags=re.IGNORECASE,
    )
    if m:
        date_part = f"{int(m.group(1)):02d}-{m.group(2)[:3].title()}-{m.group(3)}"
        if m.group(4):
            ampm = f" {m.group(5).upper()}" if m.group(5) else ""
            return f"{date_part} {m.group(4)}{ampm}"
        return date_part

    m_num = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})", s)
    if m_num:
        return f"{int(m_num.group(1)):02d}-{int(m_num.group(2)):02d}-{m_num.group(3)}"
    return _clean_text_val(s)


def _normalize_agreement_date(raw: Optional[str]) -> Optional[str]:
    """Format execution date cleanly, e.g. '16 day of November Two Thousand Ten (16.11.2010)' -> '16 November 2010'."""
    if not raw:
        return None
    s = _normalize_digits(raw).strip()
    # Prefer numeric dot/slash/dash date if present (e.g. '16.11.2010') -> '16 November 2010'
    m_num = re.search(r"\b(\d{1,2})[./\-](\d{1,2})[./\-]((?:19|20)\d{2})\b", s)
    if m_num:
        d, m, y = int(m_num.group(1)), int(m_num.group(2)), m_num.group(3)
        month_name = _MONTH_NAMES.get(m)
        if month_name and 1 <= d <= 31:
            return f"{d} {month_name} {y}"
        return f"{d:02d}-{m:02d}-{y}"

    # Textual month + 4-digit year ('16th day of November 2010' or '22-11-2024')
    m_txt = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?([A-Za-z]+),?\s+((?:19|20)\d{2})\b",
        s,
        flags=re.IGNORECASE,
    )
    if m_txt:
        d = int(m_txt.group(1))
        m_num_val = _MONTH_ABBR_TO_NUM.get(m_txt.group(2).lower())
        month_name = _MONTH_NAMES.get(m_num_val, m_txt.group(2).title()) if m_num_val else m_txt.group(2).title()
        return f"{d} {month_name} {m_txt.group(3)}"

    return _clean_text_val(s)


def _clean_party_name(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    s = _clean_text_val(raw)
    if not s:
        return None
    s = re.split(
        r",?\s+(?:S/o|D/o|W/o|C/o|Son of|Daughter of|Wife of|aged\b|R/at\b|residing at\b|hereinafter\b|ತಂದೆ\b|ಪತಿ\b|ವಯಸ್ಸು\b)",
        s,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    s = re.sub(r"^(?:Sri|Smt|Mr\.?|Mrs\.?|Ms\.?|Shri|ಶ್ರೀ|ಶ್ರೀಮತಿ)\.?\s+", "", s, flags=re.IGNORECASE)
    s = s.strip(" \t\r\n:,.-()")
    if not s or len(s) < 2:
        return None
    if s.lower() in {"na", "n/a", "nil", "none"}:
        return None
    return s


def _normalize_money_amount(raw: Optional[str], extra_words: Optional[str] = None, keep_zero: bool = False) -> Optional[str]:
    if not raw:
        return None
    s = _normalize_digits(raw).strip()
    m = re.search(r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)", s)
    if not m:
        # Check text-only "(Zero)" case
        if keep_zero and "zero" in s.lower():
            return "Rs. 0 (Zero)"
        return None
    num = m.group(1)
    try:
        numeric_val = float(num.replace(",", ""))
    except ValueError:
        numeric_val = -1.0

    if numeric_val == 0.0 and not keep_zero:
        return None
    if extra_words:
        ew = extra_words.strip()
        if ew.lower() in {"(zeru)", "zeru"}:
            ew = "(Zero)"
        elif "husdred" in ew.lower():
            ew = re.sub(r"husdred", "Hundred", ew, flags=re.IGNORECASE)
        return f"Rs. {num} {ew}".strip()
    if numeric_val == 0.0 and keep_zero:
        return "Rs. 0 (Zero)"
    return f"Rs. {num}"


def _locate_snippet_metadata(
    snippet: Optional[str],
    page_ocr_results: List[Dict[str, Any]],
    fallback_page: int = 1,
) -> Tuple[float, Optional[Any], int]:
    """Compute token OCR confidence & union bounding box for an extracted snippet."""
    if not snippet:
        return 0.0, None, fallback_page

    norm_snippet = _normalize_digits(snippet).lower()
    snippet_words = [w for w in re.split(r"[\s,:/\-().]+", norm_snippet) if len(w) >= 2]
    if not snippet_words:
        snippet_words = [norm_snippet]

    best_score = 0.0
    best_confs: List[float] = []
    best_boxes: List[Tuple[float, float, float, float]] = []
    best_page = fallback_page

    for page in page_ocr_results:
        pnum = int(page.get("page_number", 1) or 1)
        boxes = page.get("bounding_boxes", []) or []
        matched_confs: List[float] = []
        matched_rects: List[Tuple[float, float, float, float]] = []

        for tok in boxes:
            txt = _normalize_digits(str(tok.get("text", ""))).strip().lower()
            if not txt or _is_known_label(txt):
                continue
            conf = float(tok.get("confidence", 0.0) or 0.0)
            if txt in norm_snippet or any(w in txt or txt in w for w in snippet_words):
                matched_confs.append(conf)
                matched_rects.append(_get_bbox_rect(tok.get("bbox")))

        if matched_confs:
            score = len(matched_confs) / max(1, len(snippet_words))
            if score > best_score:
                best_score = score
                best_confs = matched_confs
                best_boxes = matched_rects
                best_page = pnum

    if not best_confs:
        page_confs = [float(p.get("overall_confidence", 0.0) or 0.0) for p in page_ocr_results if p.get("raw_text")]
        avg_page = (sum(page_confs) / len(page_confs)) if page_confs else 0.0
        return round(avg_page * 0.75, 4), None, fallback_page

    mean_conf = sum(best_confs) / len(best_confs)
    min_x = min(r[0] for r in best_boxes)
    min_y = min(r[1] for r in best_boxes)
    max_x = max(r[2] for r in best_boxes)
    max_y = max(r[3] for r in best_boxes)
    return round(mean_conf, 4), [[min_x, min_y], [max_x, min_y], [max_x, max_y], [min_x, max_y]], best_page


class AgreementOfSaleExtractor:
    """Dedicated Karnataka Government e-Stamp Agreement of Sale extractor (12 e-Stamp + 2 Agreement fields)."""

    def __init__(self, page_ocr_results: List[Dict[str, Any]]):
        self.pages = page_ocr_results or []
        self.full_text = "\n".join(str(p.get("raw_text", "") or "") for p in self.pages)
        self.norm_text = _normalize_digits(self.full_text)

    def _build_field(
        self,
        raw_val: Optional[str],
        norm_val: Optional[str],
        format_valid: bool,
        anchor_hit: bool,
        direct_conf: Optional[float] = None,
        direct_bbox: Optional[Any] = None,
        page_hint: int = 1,
    ) -> Dict[str, Any]:
        if not norm_val:
            return {
                "extracted_value": None,
                "normalized_value": None,
                "ocr_confidence": 0.0,
                "validation_confidence": 0.0,
                "requires_human_review": True,
                "bbox": None,
                "page_number": page_hint,
            }

        if direct_conf is not None:
            ocr_conf = round(float(direct_conf), 4)
            bbox = direct_bbox
            page_num = page_hint
        else:
            ocr_conf, bbox, page_num = _locate_snippet_metadata(norm_val, self.pages, fallback_page=page_hint)

        val_conf = round(
            0.50 * (1.0 if format_valid else 0.45)
            + 0.30 * (1.0 if anchor_hit else 0.40)
            + 0.20 * (1.0 if len(norm_val) >= 1 else 0.30),
            4,
        )
        requires_review = (ocr_conf < AGREEMENT_REVIEW_THRESHOLD) or (val_conf < AGREEMENT_REVIEW_THRESHOLD)
        return {
            "extracted_value": raw_val or norm_val,
            "normalized_value": norm_val,
            "ocr_confidence": ocr_conf,
            "validation_confidence": val_conf,
            "requires_human_review": requires_review,
            "bbox": bbox,
            "page_number": page_num,
        }

    def _find_spatial_row_value(
        self,
        label_aliases: Tuple[str, ...],
        exclude_substrings: Tuple[str, ...] = (),
        fuzzy_threshold: float = 0.72,
    ) -> Optional[Dict[str, Any]]:
        """Locate an e-Stamp left-column label token and return its horizontally aligned right-column value token."""
        for page in self.pages:
            pnum = int(page.get("page_number", 1) or 1)
            tokens = page.get("bounding_boxes", []) or []
            if not tokens:
                continue

            best_lbl = None
            best_score = 0.0
            for tok in tokens:
                raw_t = str(tok.get("text", "") or "").strip()
                if not raw_t:
                    continue
                low = re.sub(r"[:\-]+$", "", raw_t.lower()).strip()
                if any(ex in low for ex in exclude_substrings):
                    continue
                for alias in label_aliases:
                    if alias == low or (len(alias) >= 8 and alias in low):
                        score = 1.0
                    else:
                        score = difflib.SequenceMatcher(None, alias, low).ratio()
                    if score >= fuzzy_threshold and score > best_score:
                        best_score = score
                        best_lbl = tok

            if not best_lbl:
                continue

            lx1, ly1, lx2, ly2 = _get_bbox_rect(best_lbl.get("bbox"))
            l_cy = (ly1 + ly2) / 2.0
            l_h = max(14.0, ly2 - ly1)

            # Find right-hand token aligned on the same horizontal row
            right_candidates = []
            for tok in tokens:
                if tok is best_lbl:
                    continue
                rx1, ry1, rx2, ry2 = _get_bbox_rect(tok.get("bbox"))
                r_cy = (ry1 + ry2) / 2.0
                if rx1 > lx2 + 15 and abs(r_cy - l_cy) <= max(18.0, l_h * 0.85):
                    right_candidates.append((rx1, tok))

            if right_candidates:
                right_candidates.sort(key=lambda pair: pair[0])
                val_tok = right_candidates[0][1]
                vx1, vy1, vx2, vy2 = _get_bbox_rect(val_tok.get("bbox"))
                val_text = _clean_text_val(str(val_tok.get("text", "") or ""))
                if not val_text:
                    continue

                # Check optional parenthesized sub-line right underneath (e.g. '(Zero)', '(Two Hundred only)')
                sub_line = None
                for tok in tokens:
                    sx1, sy1, sx2, sy2 = _get_bbox_rect(tok.get("bbox"))
                    stxt = str(tok.get("text", "") or "").strip()
                    if (
                        stxt.startswith("(")
                        and abs(sx1 - vx1) <= 45
                        and 2 <= (sy1 - vy2) <= 40
                    ):
                        sub_line = stxt
                        break

                return {
                    "text": val_text,
                    "sub_line": sub_line,
                    "confidence": float(val_tok.get("confidence", 0.0) or 0.0),
                    "bbox": val_tok.get("bbox"),
                    "page_number": pnum,
                }
        return None

    def _find_line_value(
        self,
        patterns: Tuple[str, ...],
        allow_next_line: bool = True,
    ) -> Optional[str]:
        """Extract text value via inline or next-line regex fallback when bounding boxes are unavailable."""
        lines = [ln.strip() for ln in self.norm_text.splitlines() if ln.strip()]
        for pat in patterns:
            for idx, ln in enumerate(lines):
                m = re.match(rf"^(?:{pat})\s*[:\-]\s*(.+)$", ln, flags=re.IGNORECASE)
                if m:
                    cand = _clean_text_val(m.group(1))
                    if cand and not _is_known_label(cand):
                        return cand
                if allow_next_line and re.match(rf"^(?:{pat})\s*[:\-]?\s*$", ln, flags=re.IGNORECASE):
                    if idx + 1 < len(lines):
                        nxt = _clean_text_val(lines[idx + 1])
                        if nxt and not _is_known_label(nxt):
                            return nxt
        return None

    def _extract_estamp_details(self) -> Dict[str, Dict[str, Any]]:
        txt = self.norm_text
        results: Dict[str, Dict[str, Any]] = {}

        # 1. Certificate Number
        row_cert = self._find_spatial_row_value(("certificate no.", "certificate no", "certificate number", "ಪ್ರಮಾಣಪತ್ರ ಸಂಖ್ಯೆ"))
        cert_raw = row_cert["text"] if row_cert else None
        if not cert_raw:
            m_cert = re.search(r"\b([I1]N\s*[-–]?\s*KA\s*[0-9A-Z\-]{6,})\b", txt, flags=re.IGNORECASE)
            if m_cert:
                cert_raw = m_cert.group(1)
            else:
                cert_raw = self._find_line_value((r"Certificate\s+No\.?", r"Certificate\s+Number", r"ಪ್ರಮಾಣಪತ್ರ\s+ಸಂಖ್ಯೆ"))
        cert_norm = None
        if cert_raw:
            fixed = re.sub(r"\s+", "", cert_raw).upper().replace("–", "-")
            fixed = re.sub(r"^1N", "IN", fixed)
            if re.match(r"^[A-Z0-9\-]{6,}$", fixed):
                cert_norm = fixed
        results["certificate_number"] = self._build_field(
            cert_raw,
            cert_norm,
            bool(cert_norm and re.match(r"^[A-Z]{2}-[A-Z]{2}", cert_norm)),
            bool(row_cert or cert_norm),
            direct_conf=row_cert["confidence"] if row_cert else None,
            direct_bbox=row_cert["bbox"] if row_cert else None,
            page_hint=row_cert["page_number"] if row_cert else 1,
        )

        # 2. Certificate Issued Date
        row_issue = self._find_spatial_row_value(("certificate issued date", "issued date", "ಪ್ರಮಾಣಪತ್ರ ವಿತರಣಾ ದಿನಾಂಕ"))
        issue_raw = row_issue["text"] if row_issue else self._find_line_value(
            (r"Certificate\s+Issued\s+Date", r"Issued\s+Date", r"ಪ್ರಮಾಣಪತ್ರ\s+ವಿತರಣಾ\s+ದಿನಾಂಕ")
        )
        issue_norm = _normalize_estamp_issue_date(issue_raw)
        results["certificate_issue_date"] = self._build_field(
            issue_raw,
            issue_norm,
            bool(issue_norm),
            bool(row_issue or issue_norm),
            direct_conf=row_issue["confidence"] if row_issue else None,
            direct_bbox=row_issue["bbox"] if row_issue else None,
            page_hint=row_issue["page_number"] if row_issue else 1,
        )

        # 3. Account Reference
        row_acc = self._find_spatial_row_value(("account reference", "account ref", "ಖಾತೆ ಉಲ್ಲೇಖ"))
        acc_raw = row_acc["text"] if row_acc else self._find_line_value((r"Account\s+Reference", r"Account\s+Ref\.?"))
        acc_norm = _clean_text_val(acc_raw)
        results["account_reference"] = self._build_field(
            acc_raw,
            acc_norm,
            bool(acc_norm and len(acc_norm) >= 3),
            bool(row_acc or acc_norm),
            direct_conf=row_acc["confidence"] if row_acc else None,
            direct_bbox=row_acc["bbox"] if row_acc else None,
            page_hint=row_acc["page_number"] if row_acc else 1,
        )

        # 4. Unique Document Reference
        row_udr = self._find_spatial_row_value(("unique doc. reference", "unique document reference", "unique doc reference"))
        udr_raw = row_udr["text"] if row_udr else self._find_line_value((r"Unique\s+Doc\.?\s*Reference", r"Unique\s+Document\s+Reference"))
        udr_norm = re.sub(r"\s+", "", udr_raw).upper() if udr_raw else None
        results["unique_document_reference"] = self._build_field(
            udr_raw,
            udr_norm,
            bool(udr_norm and len(udr_norm) >= 6),
            bool(row_udr or udr_norm),
            direct_conf=row_udr["confidence"] if row_udr else None,
            direct_bbox=row_udr["bbox"] if row_udr else None,
            page_hint=row_udr["page_number"] if row_udr else 1,
        )

        # 5. Purchased By
        row_pur = self._find_spatial_row_value(("purchased by", "ಖರೀದಿಸಿದವರು"))
        pur_raw = row_pur["text"] if row_pur else self._find_line_value((r"Purchased\s+by", r"ಖರೀದಿಸಿದವರು"))
        pur_norm = _clean_party_name(pur_raw)
        results["purchased_by"] = self._build_field(
            pur_raw,
            pur_norm,
            bool(pur_norm),
            bool(row_pur or pur_norm),
            direct_conf=row_pur["confidence"] if row_pur else None,
            direct_bbox=row_pur["bbox"] if row_pur else None,
            page_hint=row_pur["page_number"] if row_pur else 1,
        )

        # 6. Description of Document (guard against matching plain "Description")
        row_dod = self._find_spatial_row_value(("description of document", "description of documot", "description of doc"))
        dod_raw = row_dod["text"] if row_dod else self._find_line_value((r"Description\s+of\s+Document", r"ದಾಖಲೆಯ\s+ವಿವರ"))
        dod_norm = _clean_text_val(dod_raw)
        results["description_of_document"] = self._build_field(
            dod_raw,
            dod_norm,
            bool(dod_norm),
            bool(row_dod or dod_norm),
            direct_conf=row_dod["confidence"] if row_dod else None,
            direct_bbox=row_dod["bbox"] if row_dod else None,
            page_hint=row_dod["page_number"] if row_dod else 1,
        )

        # 7. Description (exclude "Description of Document")
        row_desc = self._find_spatial_row_value(
            ("description", "ವಿವರಣೆ"),
            exclude_substrings=("document", "documot", "documoft", "doc"),
            fuzzy_threshold=0.80,
        )
        desc_raw = row_desc["text"] if row_desc else self._find_line_value((r"Description", r"ವಿವರಣೆ"))
        desc_norm = _clean_text_val(desc_raw)
        results["description"] = self._build_field(
            desc_raw,
            desc_norm,
            bool(desc_norm),
            bool(row_desc or desc_norm),
            direct_conf=row_desc["confidence"] if row_desc else None,
            direct_bbox=row_desc["bbox"] if row_desc else None,
            page_hint=row_desc["page_number"] if row_desc else 1,
        )

        # 8. Consideration Price (Rs.) — separate from Stamp Duty Amount
        row_cp = self._find_spatial_row_value(("consideration price (rs.)", "consideration price", "ಪ್ರತಿಫಲ ಮೌಲ್ಯ"))
        cp_raw = row_cp["text"] if row_cp else self._find_line_value((r"Consideration\s+Price(?:\s*\(Rs\.?\))?", r"ಪ್ರತಿಫಲ\s+ಮೌಲ್ಯ"))
        cp_sub = row_cp.get("sub_line") if row_cp else None
        cp_norm = _normalize_money_amount(cp_raw, extra_words=cp_sub, keep_zero=True)
        results["consideration_price"] = self._build_field(
            f"{cp_raw} {cp_sub}".strip() if cp_raw and cp_sub else cp_raw,
            cp_norm,
            bool(cp_norm),
            bool(row_cp or cp_norm),
            direct_conf=row_cp["confidence"] if row_cp else None,
            direct_bbox=row_cp["bbox"] if row_cp else None,
            page_hint=row_cp["page_number"] if row_cp else 1,
        )

        # 9. Seller <- strictly mapped from First Party (with BETWEEN recital initial enhancement when exact suffix matches)
        row_fp = self._find_spatial_row_value(("first party", "ಮೊದಲನೇ ಪಕ್ಷ"))
        fp_raw = row_fp["text"] if row_fp else self._find_line_value((r"First\s+Party", r"ಮೊದಲನೇ\s+ಪಕ್ಷ", r"Seller(?:\s+Name)?", r"Vendor(?:\s+Name)?", r"ಮಾರಾಟಗಾರ"))
        seller_norm = _clean_party_name(fp_raw)
        # If watermark clipped initial (e.g. 'PRABHAKAR') while BETWEEN clause directly below says 'SRI. G.PRABHAKAR', recover initial cleanly
        if seller_norm and " " not in seller_norm and "." not in seller_norm:
            m_bet = re.search(
                rf"\bBETWEEN\b[:\s]*(?:Sri|Smt|Mr\.?|Mrs\.?|Shri)?\.?\s*([A-Z]\.?\s*{re.escape(seller_norm)})",
                txt,
                flags=re.IGNORECASE,
            )
            if m_bet:
                seller_norm = _clean_party_name(m_bet.group(1)) or seller_norm
        results["seller_name"] = self._build_field(
            fp_raw,
            seller_norm,
            bool(seller_norm),
            bool(row_fp or seller_norm),
            direct_conf=row_fp["confidence"] if row_fp else None,
            direct_bbox=row_fp["bbox"] if row_fp else None,
            page_hint=row_fp["page_number"] if row_fp else 1,
        )

        # 10. Buyer <- strictly mapped from Second Party
        row_sp = self._find_spatial_row_value(("second party", "ಎರಡನೇ ಪಕ್ಷ"))
        sp_raw = row_sp["text"] if row_sp else self._find_line_value((r"Second\s+Party", r"ಎರಡನೇ\s+ಪಕ್ಷ", r"Buyer(?:\s+Name)?", r"Purchaser(?:\s+Name)?", r"ಖರೀದಿದಾರ"))
        buyer_norm = _clean_party_name(sp_raw)
        results["buyer_name"] = self._build_field(
            sp_raw,
            buyer_norm,
            bool(buyer_norm),
            bool(row_sp or buyer_norm),
            direct_conf=row_sp["confidence"] if row_sp else None,
            direct_bbox=row_sp["bbox"] if row_sp else None,
            page_hint=row_sp["page_number"] if row_sp else 1,
        )

        # 11. Stamp Duty Paid By
        row_sdp = self._find_spatial_row_value(("stamp duty paid by", "stamp duty pald by", "ಮುದ್ರಾಂಕ ಶುಲ್ಕ ಪಾವತಿಸಿದವರು"))
        sdp_raw = row_sdp["text"] if row_sdp else self._find_line_value((r"Stamp\s+Duty\s+Pa[il]d\s+By",))
        sdp_norm = _clean_party_name(sdp_raw)
        results["stamp_duty_paid_by"] = self._build_field(
            sdp_raw,
            sdp_norm,
            bool(sdp_norm),
            bool(row_sdp or sdp_norm),
            direct_conf=row_sdp["confidence"] if row_sdp else None,
            direct_bbox=row_sdp["bbox"] if row_sdp else None,
            page_hint=row_sdp["page_number"] if row_sdp else 1,
        )

        # 12. Stamp Duty Amount (Rs.)
        row_sda = self._find_spatial_row_value(("stamp duty amount(rs.)", "stamp duty amount (rs.)", "stamp duty amount", "ಮುದ್ರಾಂಕ ಶುಲ್ಕ"))
        sda_raw = row_sda["text"] if row_sda else self._find_line_value((r"Stamp\s+Duty\s+Amount(?:\s*\(Rs\.?\))?", r"ಮುದ್ರಾಂಕ\s+ಶುಲ್ಕ"))
        sda_sub = row_sda.get("sub_line") if row_sda else None
        sda_norm = _normalize_money_amount(sda_raw, extra_words=sda_sub, keep_zero=False)
        results["stamp_duty_amount"] = self._build_field(
            f"{sda_raw} {sda_sub}".strip() if sda_raw and sda_sub else sda_raw,
            sda_norm,
            bool(sda_norm),
            bool(row_sda or sda_norm),
            direct_conf=row_sda["confidence"] if row_sda else None,
            direct_bbox=row_sda["bbox"] if row_sda else None,
            page_hint=row_sda["page_number"] if row_sda else 1,
        )

        return results

    def _extract_agreement_details(self) -> Dict[str, Dict[str, Any]]:
        """Extract Agreement Type and Agreement Date strictly from the agreement body below the e-Stamp header."""
        txt = self.norm_text
        # Isolate body below divider if present so e-Stamp header fields ("Certificate Issued Date") are never confused
        divider = re.search(r"Please\s+write\s+or\s+type\s+below\s+this\s+line[.\s]*", txt, flags=re.IGNORECASE)
        body = txt[divider.end():] if divider else txt

        # 13. Agreement Type
        ag_type_raw = None
        ag_type_norm = None
        m_type_lbl = re.search(r"(?:Agreement\s+Type|ಒಪ್ಪಂದದ\s+ವಿಧ)\s*[:\-]\s*([^\n]+)", body, flags=re.IGNORECASE)
        if m_type_lbl:
            ag_type_raw = m_type_lbl.group(1).strip()
            ag_type_norm = _clean_text_val(ag_type_raw)
        else:
            m_title = re.search(
                r"\b(Agreement\s+(?:of|for)\s+Sale|Sale\s+Agreement|ಕ್ರಯದ\s+ಕರಾರು(?:\s+ಪತ್ರ)?|ಮಾರಾಟದ?\s+ಒಪ್ಪಂದ)\b",
                body,
                flags=re.IGNORECASE,
            )
            if m_title:
                ag_type_raw = m_title.group(1).strip()
                if ag_type_raw.lower() == "agreement of sale":
                    ag_type_norm = "Agreement of Sale"
                elif ag_type_raw.lower() == "agreement for sale":
                    ag_type_norm = "Agreement for Sale"
                else:
                    ag_type_norm = _clean_text_val(ag_type_raw)

        # 14. Agreement Date (explicit label or execution recital)
        ag_date_raw = None
        ag_date_norm = None
        m_agd = re.search(
            r"(?:Agreement\s+Date|Date\s+of\s+Agreement|ಕರಾರು\s+ದಿನಾಂಕ|ಒಪ್ಪಂದದ\s+ದಿನಾಂಕ)\s*[:\-]\s*([^\n]+)",
            body,
            flags=re.IGNORECASE,
        )
        if m_agd:
            ag_date_raw = m_agd.group(1).strip()
            ag_date_norm = _normalize_agreement_date(ag_date_raw)
        else:
            m_rec = re.search(
                r"(?:made\s+(?:and\s+executed\s+)?on|executed\s+on)\s+(?:this\s+)?(?:is\s+made\s+and\s+(?:executed\s+)?on\s+(?:this\s+)?)?"
                r"(\d{1,2}(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?[A-Za-z]+[\s,]+(?:\d{4}|(?:Two\s+Thousand|One\s+Thousand)[A-Za-z\s]{0,30})(?:\(\s*\d{1,2}[./\-]\d{1,2}[./\-]\d{2,4}\s*\))?|\d{1,2}[./\-]\d{1,2}[./\-]\d{2,4})",
                body,
                flags=re.IGNORECASE,
            )
            if m_rec:
                ag_date_raw = m_rec.group(1).strip()
                ag_date_norm = _normalize_agreement_date(ag_date_raw)
            else:
                m_ka_dt = re.search(
                    r"(?:ಕ್ರಯದ\s+ಕರಾರು|ಮಾರಾಟ\s+ಒಪ್ಪಂದ)[^.\n]{0,80}?(\d{1,2}[./\-]\d{1,2}[./\-]\d{2,4})",
                    body,
                    flags=re.IGNORECASE,
                )
                if m_ka_dt:
                    ag_date_raw = m_ka_dt.group(1).strip()
                    ag_date_norm = _normalize_agreement_date(ag_date_raw)

        return {
            "agreement_type": self._build_field(
                ag_type_raw, ag_type_norm, bool(ag_type_norm), bool(ag_type_norm), page_hint=1
            ),
            "agreement_date": self._build_field(
                ag_date_raw, ag_date_norm, bool(ag_date_norm), bool(ag_date_norm), page_hint=1
            ),
        }

    def extract_all(self) -> Dict[str, Any]:
        """Extract strictly the 12 e-Stamp fields + 2 Agreement Details fields (14 total)."""
        fields: Dict[str, Dict[str, Any]] = {}
        fields.update(self._extract_estamp_details())
        fields.update(self._extract_agreement_details())

        non_empty_confs = [
            f["ocr_confidence"] for f in fields.values() if f.get("normalized_value")
        ]
        overall_confidence = (
            round(sum(non_empty_confs) / len(fields), 4) if fields and non_empty_confs else 0.0
        )

        record_values = {k: v.get("normalized_value") for k, v in fields.items()}
        record_values["overall_confidence"] = overall_confidence
        return {
            "fields": fields,
            "record_values": record_values,
            "overall_confidence": overall_confidence,
        }


def associate_agreement_with_land_records(
    db: Session,
    agreement: Any,
) -> Dict[str, Optional[str]]:
    """Optionally associate Agreement of Sale with an existing Landowner / RTC record when seller matches uniquely."""
    agreement.matched_rtc_record_id = None
    agreement.matched_landowner_id = None
    agreement.matched_cadastral_parcel_id = None

    seller_norm = (agreement.seller_name or "").strip().casefold()
    if not seller_norm:
        agreement.match_notes = "No reliable seller match available."
        return {"rtc_record_id": None, "landowner_id": None, "cadastral_parcel_id": None}

    rtcs = db.query(RTCRecord).options(joinedload(RTCRecord.owners)).all()
    exact_matches: List[Tuple[Any, Any]] = []
    for rtc in rtcs:
        for lo in rtc.owners or []:
            lo_norm = (lo.owner_name or "").strip().casefold()
            if not lo_norm:
                continue
            if lo_norm == seller_norm or difflib.SequenceMatcher(None, seller_norm, lo_norm).ratio() >= 0.88:
                exact_matches.append((rtc, lo))

    if len(exact_matches) == 1:
        rtc, lo = exact_matches[0]
        agreement.matched_rtc_record_id = rtc.id
        agreement.matched_landowner_id = lo.id
        agreement.match_notes = (
            f"Seller '{lo.owner_name}' matched RTC Survey {rtc.survey_number or '-'}/{rtc.hissa_number or '-'}"
            f" ({rtc.village or 'Unknown Village'})"
        )
    elif len(exact_matches) > 1:
        agreement.match_notes = (
            f"Multiple RTC records found for seller '{agreement.seller_name}'; manual parcel selection recommended."
        )
    else:
        agreement.match_notes = "No matching RTC landowner record found in database."

    return {
        "rtc_record_id": agreement.matched_rtc_record_id,
        "landowner_id": agreement.matched_landowner_id,
        "cadastral_parcel_id": None,
    }
