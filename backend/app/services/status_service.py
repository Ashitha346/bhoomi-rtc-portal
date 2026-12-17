from datetime import datetime, date, time, timedelta, timezone, tzinfo
from typing import Dict, List, Optional, Tuple, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from sqlalchemy.orm import Session
from sqlalchemy import desc

from backend.app.config import settings
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.processing_job import ProcessingJob, JobStatus
from backend.app.models.ocr_result import OCRResult
from backend.app.models.verification_history import VerificationHistory
from backend.app.models.audit_log import AuditLog


# Unified lifecycle partitions
FAILED_PROCESSING_STATUSES = {
    ProcessingStatus.PROCESSING_FAILED.value,
    ProcessingStatus.REUPLOAD_REQUIRED.value,
}
AWAITING_VERIFICATION_STATUSES = {
    ProcessingStatus.PENDING_VERIFICATION.value,
    ProcessingStatus.UNDER_VERIFICATION.value,
}
OCR_PROCESSING_STATUSES = {
    ProcessingStatus.UPLOADED.value,
    ProcessingStatus.VALIDATING.value,
    ProcessingStatus.OCR_PENDING.value,
    ProcessingStatus.OCR_PROCESSING.value,
    ProcessingStatus.EXTRACTION_COMPLETED.value,
}
IN_PROGRESS_PROCESSING_STATUSES = AWAITING_VERIFICATION_STATUSES | OCR_PROCESSING_STATUSES


def get_app_tz() -> tzinfo:
    """Return configured display/boundary timezone (default Asia/Kolkata / IST)."""
    tz_name = (settings.APP_TIMEZONE or "Asia/Kolkata").strip()
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        if tz_name == "Asia/Kolkata":
            return timezone(timedelta(hours=5, minutes=30))
        return timezone.utc


def ensure_aware_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize naive datetimes (e.g. from SQLite) to UTC-aware datetimes."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def ist_day_bounds(target_date: date, tz: Optional[tzinfo] = None) -> Tuple[datetime, datetime]:
    """Return (start_utc, end_utc) covering the inclusive calendar date in IST."""
    tz = tz or get_app_tz()
    start_local = datetime.combine(target_date, time.min, tzinfo=tz)
    end_local = datetime.combine(target_date, time.max, tzinfo=tz)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def get_ist_period_starts(now_utc: Optional[datetime] = None) -> Tuple[datetime, datetime, datetime, date]:
    """Return UTC start timestamps for today, this week (Mon), this month in configured IST."""
    tz = get_app_tz()
    now_utc = ensure_aware_utc(now_utc) or datetime.now(timezone.utc)
    now_local = now_utc.astimezone(tz)
    today_date = now_local.date()

    today_start_local = datetime.combine(today_date, time.min, tzinfo=tz)
    week_start_local = today_start_local - timedelta(days=today_start_local.weekday())
    month_start_local = datetime(now_local.year, now_local.month, 1, 0, 0, 0, tzinfo=tz)

    return (
        today_start_local.astimezone(timezone.utc),
        week_start_local.astimezone(timezone.utc),
        month_start_local.astimezone(timezone.utc),
        today_date,
    )


def resolve_lifecycle_status(doc: Document) -> Dict[str, str]:
    """Compute a single consistent lifecycle status, badge label key, and filter group.

    Guarantees that failed documents (PROCESSING_FAILED, REUPLOAD_REQUIRED) never report
    PENDING_VERIFICATION as their verification/lifecycle status.
    """
    proc_val = doc.processing_status.value if hasattr(doc.processing_status, "value") else str(doc.processing_status)
    ver_val = doc.verification_status.value if hasattr(doc.verification_status, "value") else str(doc.verification_status)

    if proc_val in FAILED_PROCESSING_STATUSES or ver_val == VerificationStatus.FAILED.value:
        lifecycle = proc_val if proc_val in FAILED_PROCESSING_STATUSES else ProcessingStatus.PROCESSING_FAILED.value
        return {
            "lifecycle_status": lifecycle,
            "badge_status": "FAILED",
            "status_group": "attention",
            "verification_status": (
                VerificationStatus.REPROCESS_REQUIRED.value
                if lifecycle == ProcessingStatus.REUPLOAD_REQUIRED.value
                else VerificationStatus.FAILED.value
            ),
        }

    if proc_val == ProcessingStatus.VERIFIED.value or ver_val == VerificationStatus.VERIFIED.value:
        return {
            "lifecycle_status": ProcessingStatus.VERIFIED.value,
            "badge_status": "VERIFIED",
            "status_group": "verified",
            "verification_status": VerificationStatus.VERIFIED.value,
        }

    if proc_val in AWAITING_VERIFICATION_STATUSES:
        normalized_ver = (
            VerificationStatus.UNDER_VERIFICATION.value
            if proc_val == ProcessingStatus.UNDER_VERIFICATION.value
            else VerificationStatus.PENDING_VERIFICATION.value
        )
        return {
            "lifecycle_status": proc_val,
            "badge_status": "AWAITING_VERIFICATION",
            "status_group": "in_progress",
            "verification_status": normalized_ver,
        }

    # Earlier in-progress stages: UPLOADED, VALIDATING, OCR_PENDING, OCR_PROCESSING, EXTRACTION_COMPLETED
    lifecycle = proc_val if proc_val in OCR_PROCESSING_STATUSES else ProcessingStatus.OCR_PENDING.value
    normalized_ver = (
        VerificationStatus.REPROCESS_REQUIRED.value
        if ver_val == VerificationStatus.REPROCESS_REQUIRED.value
        else VerificationStatus.NOT_STARTED.value
    )
    return {
        "lifecycle_status": lifecycle,
        "badge_status": "OCR_PROCESSING",
        "status_group": "in_progress",
        "verification_status": normalized_ver,
    }


def map_friendly_failure_reason(
    raw_error: Optional[str],
    lifecycle_status: Optional[str] = None,
) -> Optional[Dict[str, str]]:
    """Map internal processing errors or remarks to safe, user-friendly bilingual messages."""
    if lifecycle_status and lifecycle_status not in FAILED_PROCESSING_STATUSES:
        return None

    text = (raw_error or "").lower()

    if lifecycle_status == ProcessingStatus.REUPLOAD_REQUIRED.value or "reupload" in text:
        return {
            "en": "A clearer scan is required. Please upload the document again.",
            "ka": "ಹೆಚ್ಚು ಸ್ಪಷ್ಟವಾದ ಸ್ಕ್ಯಾನ್ ಅಗತ್ಯವಿದೆ. ದಯವಿಟ್ಟು ದಾಖಲೆಯನ್ನು ಮತ್ತೆ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.",
        }

    if any(k in text for k in ("corrupt", "decode", "pdf", "truncated", "cannot identify image", "file not found")):
        return {
            "en": "The uploaded file appears damaged or unreadable. Please upload a new copy.",
            "ka": "ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ಫೈಲ್ ಹಾಳಾಗಿದೆ ಅಥವಾ ಓದಲು ಸಾಧ್ಯವಾಗುತ್ತಿಲ್ಲ. ದಯವಿಟ್ಟು ಹೊಸ ಪ್ರತಿಯನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.",
        }

    if any(k in text for k in ("timeout", "timed out", "max attempts", "interrupted")):
        return {
            "en": "Processing took too long. Please upload the document again.",
            "ka": "ಪ್ರಕ್ರಿಯೆಗೆ ಹೆಚ್ಚು ಸಮಯ ತೆಗೆದುಕೊಂಡಿತು. ದಯವಿಟ್ಟು ದಾಖಲೆಯನ್ನು ಮತ್ತೆ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.",
        }

    return {
        "en": "The page could not be read. Please upload a clearer scan.",
        "ka": "ಪುಟವನ್ನು ಓದಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಹೆಚ್ಚು ಸ್ಪಷ್ಟವಾದ ಸ್ಕ್ಯಾನ್ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.",
    }


def get_verified_timestamp(db: Session, doc: Document) -> Optional[datetime]:
    """Resolve the timestamp when a document was verified, or None if not verified."""
    resolved = resolve_lifecycle_status(doc)
    if resolved["lifecycle_status"] != ProcessingStatus.VERIFIED.value:
        return None

    hist = (
        db.query(VerificationHistory)
        .filter(
            VerificationHistory.document_id == doc.id,
            VerificationHistory.action.in_(["VERIFY", "VERIFIED", "SUBMITTED", "SUBMIT_VERIFICATION"]),
        )
        .order_by(desc(VerificationHistory.created_at))
        .first()
    )
    if hist and hist.created_at:
        return ensure_aware_utc(hist.created_at)
    return ensure_aware_utc(doc.updated_at)


CLEARER_SCAN_REASON_KA = {
    "Blurry or unreadable": "ಅಸ್ಪಷ್ಟವಾಗಿದೆ ಅಥವಾ ಓದಲು ಸಾಧ್ಯವಿಲ್ಲ",
    "Page cut off": "ಪುಟವು ಕತ್ತರಿಸಲ್ಪಟ್ಟಿದೆ",
    "Wrong document type": "ತಪ್ಪು ದಾಖಲೆ ಪ್ರಕಾರ",
    "Other": "ಇತರೆ",
}


def get_latest_failure_reason(db: Session, doc: Document) -> Optional[Dict[str, str]]:
    """Return friendly failure message dict {en, ka} for failed documents only."""
    resolved = resolve_lifecycle_status(doc)
    if resolved["status_group"] != "attention":
        return None

    if resolved["lifecycle_status"] == ProcessingStatus.REUPLOAD_REQUIRED.value:
        clearer_hist = (
            db.query(VerificationHistory)
            .filter(
                VerificationHistory.document_id == doc.id,
                VerificationHistory.action == "REQUEST_CLEARER_SCAN",
            )
            .order_by(desc(VerificationHistory.created_at))
            .first()
        )
        if clearer_hist:
            reason_text = (clearer_hist.field_key or clearer_hist.remarks or "").strip()
            if reason_text:
                ka_reason = CLEARER_SCAN_REASON_KA.get(reason_text, reason_text)
                return {
                    "en": f"A clearer scan is needed: {reason_text}",
                    "ka": f"ಹೆಚ್ಚು ಸ್ಪಷ್ಟವಾದ ಸ್ಕ್ಯಾನ್ ಅಗತ್ಯವಿದೆ: {ka_reason}",
                }

    latest_job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.document_id == doc.id)
        .order_by(desc(ProcessingJob.scheduled_at))
        .first()
    )
    raw_err = latest_job.error_message if latest_job else None
    return map_friendly_failure_reason(raw_err, resolved["lifecycle_status"])


def build_uploader_timeline(db: Session, doc: Document) -> List[Dict[str, Any]]:
    """Build uploader-safe lifecycle timeline from stored timestamps and audit logs."""
    resolved = resolve_lifecycle_status(doc)
    badge = resolved["badge_status"]

    latest_job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.document_id == doc.id)
        .order_by(desc(ProcessingJob.scheduled_at))
        .first()
    )
    latest_ocr = (
        db.query(OCRResult)
        .filter(OCRResult.document_id == doc.id)
        .order_by(desc(OCRResult.processed_at))
        .first()
    )
    verified_at = get_verified_timestamp(db, doc)

    # Check audit log fallback timestamps for this uploader's document
    audit_rows = (
        db.query(AuditLog)
        .filter(
            AuditLog.employee_id == doc.uploaded_by_id,
            AuditLog.action.in_(["OCR_COMPLETED", "OCR_FAILED"]),
        )
        .order_by(desc(AuditLog.created_at))
        .limit(50)
        .all()
    )
    ocr_completed_audit_ts = None
    ocr_failed_audit_ts = None
    for row in audit_rows:
        details = row.details or {}
        if str(details.get("document_id")) == str(doc.id):
            if row.action == "OCR_COMPLETED" and ocr_completed_audit_ts is None:
                ocr_completed_audit_ts = ensure_aware_utc(row.created_at)
            elif row.action == "OCR_FAILED" and ocr_failed_audit_ts is None:
                ocr_failed_audit_ts = ensure_aware_utc(row.created_at)

    ocr_done_ts = (
        (ensure_aware_utc(latest_job.completed_at) if latest_job and latest_job.completed_at else None)
        or (ensure_aware_utc(latest_ocr.processed_at) if latest_ocr else None)
        or ocr_completed_audit_ts
    )

    uploaded_ts = ensure_aware_utc(doc.uploaded_at)

    steps: List[Dict[str, Any]] = [
        {
            "key": "uploaded",
            "state": "done",
            "timestamp": uploaded_ts,
        }
    ]

    if badge == "FAILED":
        fail_ts = (
            ocr_failed_audit_ts
            or (ensure_aware_utc(latest_job.completed_at) if latest_job and latest_job.completed_at else None)
            or ensure_aware_utc(doc.updated_at)
        )
        steps.append({
            "key": "ocr_failed",
            "state": "failed",
            "timestamp": fail_ts,
        })
        return steps

    if badge == "OCR_PROCESSING":
        steps.append({
            "key": "ocr_processing",
            "state": "current",
            "timestamp": ensure_aware_utc(latest_job.started_at) if latest_job and latest_job.started_at else None,
        })
        steps.append({
            "key": "awaiting_verification",
            "state": "pending",
            "timestamp": None,
        })
        steps.append({
            "key": "verified",
            "state": "pending",
            "timestamp": None,
        })
        return steps

    # AWAITING_VERIFICATION or VERIFIED
    awaiting_ts = ocr_done_ts or (ensure_aware_utc(doc.updated_at) if badge == "AWAITING_VERIFICATION" else None)
    steps.append({
        "key": "ocr_completed",
        "state": "done",
        "timestamp": ocr_done_ts,
    })
    steps.append({
        "key": "awaiting_verification",
        "state": "done",
        "timestamp": awaiting_ts,
    })
    steps.append({
        "key": "verified",
        "state": "done" if badge == "VERIFIED" else "pending",
        "timestamp": verified_at if badge == "VERIFIED" else None,
    })
    return steps


def get_verifier_identity(
    db: Session,
    doc: Document,
    action_row: Optional[VerificationHistory] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """Return (verifier_name, verifier_employee_id) for the verifier who verified or acted on a document."""
    if doc.assigned_verifier and doc.processing_status == ProcessingStatus.VERIFIED:
        return doc.assigned_verifier.full_name, doc.assigned_verifier.employee_id

    row = action_row
    if row is None:
        row = (
            db.query(VerificationHistory)
            .filter(
                VerificationHistory.document_id == doc.id,
                VerificationHistory.action.in_(
                    [
                        "VERIFY",
                        "VERIFIED",
                        "SUBMITTED",
                        "SUBMIT_VERIFICATION",
                        "NOT_ON_DOCUMENT",
                        "RETURN_REPROCESS",
                        "REQUEST_CLEARER_SCAN",
                    ]
                ),
            )
            .order_by(desc(VerificationHistory.created_at))
            .first()
        )
    if row and row.verifier:
        return row.verifier.full_name, row.verifier.employee_id
    if doc.assigned_verifier:
        return doc.assigned_verifier.full_name, doc.assigned_verifier.employee_id
    return None, None
