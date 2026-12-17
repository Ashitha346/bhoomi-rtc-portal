from datetime import datetime, date, time, timedelta, timezone
from typing import Optional, List
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, desc, or_

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.employee import Employee
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.document_field import DocumentField
from backend.app.models.ocr_result import OCRResult
from backend.app.models.verification_history import VerificationHistory
from backend.app.schemas.document import (
    DailyUploadCount,
    UploaderAnalyticsResponse,
    VerifierAnalyticsResponse,
    VerifierAwaitingItem,
    VerifierHistoryResponse,
    VerifierHistoryItem,
)
from backend.app.routers.auth import require_uploader, require_verifier
from backend.app.services.status_service import (
    get_app_tz,
    ensure_aware_utc,
    get_ist_period_starts,
    get_verified_timestamp,
    get_verifier_identity,
    resolve_lifecycle_status,
)

router = APIRouter(prefix="/api/v1/analytics", tags=["Analytics"])


@router.get("/uploader", response_model=UploaderAnalyticsResponse)
def get_uploader_analytics(
    current_employee: Employee = Depends(require_uploader),
    db: Session = Depends(get_db),
):
    """Retrieve actual database analytics for the current document uploader in IST.
    Strictly restricted to own documents.
    """
    user_id = current_employee.id
    tz = get_app_tz()
    today_start, week_start, month_start, today_ist = get_ist_period_starts()

    docs = db.query(Document).filter(Document.uploaded_by_id == user_id).all()

    total_uploaded = len(docs)
    uploaded_today = 0
    uploaded_this_week = 0
    uploaded_this_month = 0

    status_counts = {s.value: 0 for s in ProcessingStatus}
    group_counts = {"all": total_uploaded, "verified": 0, "in_progress": 0, "attention": 0}
    badge_counts = {
        "VERIFIED": 0,
        "AWAITING_VERIFICATION": 0,
        "OCR_PROCESSING": 0,
        "FAILED": 0,
    }

    # Build 14-day zero-filled map in IST
    start_date_14 = today_ist - timedelta(days=13)
    day_counts_map = {
        (start_date_14 + timedelta(days=i)): 0
        for i in range(14)
    }

    for doc in docs:
        up_utc = ensure_aware_utc(doc.uploaded_at)
        if up_utc is not None:
            if up_utc >= today_start:
                uploaded_today += 1
            if up_utc >= week_start:
                uploaded_this_week += 1
            if up_utc >= month_start:
                uploaded_this_month += 1
            up_ist_date = up_utc.astimezone(tz).date()
            if up_ist_date in day_counts_map:
                day_counts_map[up_ist_date] += 1

        proc_val = doc.processing_status.value if hasattr(doc.processing_status, "value") else str(doc.processing_status)
        status_counts[proc_val] = status_counts.get(proc_val, 0) + 1

        resolved = resolve_lifecycle_status(doc)
        grp = resolved["status_group"]
        badge = resolved["badge_status"]
        group_counts[grp] = group_counts.get(grp, 0) + 1
        badge_counts[badge] = badge_counts.get(badge, 0) + 1

    # Legacy categorized metrics preserved for backwards compatibility
    successfully_processed = (
        status_counts.get("EXTRACTION_COMPLETED", 0)
        + status_counts.get("PENDING_VERIFICATION", 0)
        + status_counts.get("UNDER_VERIFICATION", 0)
        + status_counts.get("VERIFIED", 0)
    )
    currently_processing = (
        status_counts.get("VALIDATING", 0)
        + status_counts.get("OCR_PROCESSING", 0)
    )
    pending_ocr = (
        status_counts.get("UPLOADED", 0)
        + status_counts.get("OCR_PENDING", 0)
    )
    failed_uploads = (
        status_counts.get("PROCESSING_FAILED", 0)
        + status_counts.get("REUPLOAD_REQUIRED", 0)
    )

    daily_uploads = []
    for i in range(14):
        d = start_date_14 + timedelta(days=i)
        daily_uploads.append(
            DailyUploadCount(
                date=d.isoformat(),
                day=d.day,
                label=d.strftime("%d %b"),
                count=day_counts_map[d],
                is_today=(d == today_ist),
            )
        )

    return UploaderAnalyticsResponse(
        total_uploaded=total_uploaded,
        uploaded_today=uploaded_today,
        uploaded_this_week=uploaded_this_week,
        uploaded_this_month=uploaded_this_month,
        successfully_processed=successfully_processed,
        currently_processing=currently_processing,
        pending_ocr=pending_ocr,
        failed_uploads=failed_uploads,
        status_counts=status_counts,
        group_counts=group_counts,
        badge_counts=badge_counts,
        daily_uploads=daily_uploads,
        timezone=settings.APP_TIMEZONE,
    )

@router.get("/verifier", response_model=VerifierAnalyticsResponse)
def get_verifier_analytics(
    current_employee: Employee = Depends(require_verifier),
    db: Session = Depends(get_db),
):
    """Retrieve real per-verifier analytics in IST for the Verifier dashboard.

    Metric definitions:
    - assigned_to_me (total_assigned): open queue documents currently claimed by this verifier.
    - pending_verification: total open queue documents visible to this verifier (unclaimed or claimed by me).
    - verified (verified_documents): total documents completed & approved by this verifier.
    - needs_correction (documents_requiring_correction): open queue documents with >=1 field flagged
      (requires_human_review == True or ocr_confidence < 0.40).
    - processed_today: documents verified or sent back by this verifier since 00:00 IST today.
    - average_verification_time_*: mean seconds from claimed_at to verified timestamp across this
      verifier's verified documents; returned only when >= 3 samples exist, otherwise null.
    """
    tz = get_app_tz()
    today_start, _, _, today_ist = get_ist_period_starts()
    user_id = current_employee.id

    open_statuses = [
        ProcessingStatus.PENDING_VERIFICATION,
        ProcessingStatus.UNDER_VERIFICATION,
        ProcessingStatus.EXTRACTION_COMPLETED,
    ]
    open_docs = (
        db.query(Document)
        .filter(
            Document.processing_status.in_(open_statuses),
            or_(
                Document.assigned_verifier_id.is_(None),
                Document.assigned_verifier_id == user_id,
            ),
        )
        .all()
    )

    assigned_to_me = sum(1 for d in open_docs if d.assigned_verifier_id == user_id)
    pending_verification = len(open_docs)

    open_doc_ids = [d.id for d in open_docs]
    flagged_doc_ids = set()
    if open_doc_ids:
        flagged_rows = (
            db.query(DocumentField.document_id)
            .filter(
                DocumentField.document_id.in_(open_doc_ids),
                or_(
                    DocumentField.requires_human_review == True,
                    DocumentField.ocr_confidence < 0.40,
                ),
            )
            .distinct()
            .all()
        )
        flagged_doc_ids = {r[0] for r in flagged_rows}
    needs_correction = len(flagged_doc_ids)

    # Documents verified by this verifier
    verified_action_doc_ids = {
        r[0]
        for r in db.query(VerificationHistory.document_id)
        .filter(
            VerificationHistory.verifier_id == user_id,
            VerificationHistory.action.in_(
                ["VERIFY", "VERIFIED", "SUBMITTED", "SUBMIT_VERIFICATION", "NOT_ON_DOCUMENT"]
            ),
        )
        .distinct()
        .all()
    }
    verified_docs = (
        db.query(Document)
        .filter(
            Document.processing_status == ProcessingStatus.VERIFIED,
            or_(
                Document.assigned_verifier_id == user_id,
                Document.id.in_(verified_action_doc_ids) if verified_action_doc_ids else False,
            ),
        )
        .all()
    )
    verified_count = len(verified_docs)

    # Documents sent back by this verifier (not currently verified)
    sent_back_rows = (
        db.query(VerificationHistory)
        .filter(
            VerificationHistory.verifier_id == user_id,
            VerificationHistory.action.in_(["RETURN_REPROCESS", "REQUEST_CLEARER_SCAN"]),
        )
        .order_by(desc(VerificationHistory.created_at))
        .all()
    )
    sent_back_doc_ids = set()
    sent_back_today_doc_ids = set()
    verified_id_set = {d.id for d in verified_docs}
    for row in sent_back_rows:
        if row.document_id not in verified_id_set:
            sent_back_doc_ids.add(row.document_id)
        ts = ensure_aware_utc(row.created_at)
        if ts is not None and ts >= today_start:
            sent_back_today_doc_ids.add(row.document_id)

    # 14-day zero-filled IST counts for verified docs + processed_today + duration stats
    start_date_14 = today_ist - timedelta(days=13)
    day_counts_map = {
        (start_date_14 + timedelta(days=i)): 0
        for i in range(14)
    }

    verified_today_ids = set()
    durations = []
    for d in verified_docs:
        ver_ts = get_verified_timestamp(db, d)
        if ver_ts is not None:
            if ver_ts >= today_start:
                verified_today_ids.add(d.id)
            ver_ist_date = ver_ts.astimezone(tz).date()
            if ver_ist_date in day_counts_map:
                day_counts_map[ver_ist_date] += 1
            if d.claimed_at:
                claim_ts = ensure_aware_utc(d.claimed_at)
                if claim_ts and ver_ts > claim_ts:
                    delta = (ver_ts - claim_ts).total_seconds()
                    if delta > 0:
                        durations.append(delta)

    processed_today = len(verified_today_ids | sent_back_today_doc_ids)

    if len(durations) >= 3:
        avg_seconds = round(sum(durations) / len(durations), 1)
        mins = int(avg_seconds // 60)
        secs = int(avg_seconds % 60)
        formatted_time = f"{mins}m {secs}s" if mins > 0 else f"{secs}s"
    else:
        avg_seconds = None
        formatted_time = None

    verified_per_day = [
        DailyUploadCount(
            date=day_date.isoformat(),
            day=day_date.day,
            label=day_date.strftime("%d %b"),
            count=day_counts_map[day_date],
            is_today=(day_date == today_ist),
        )
        for day_date in sorted(day_counts_map.keys())
    ]

    status_breakdown = {
        "verified": verified_count,
        "in_review": assigned_to_me,
        "sent_back": len(sent_back_doc_ids),
    }

    # Oldest 4 awaiting review (available or claimed by me)
    oldest_open = sorted(open_docs, key=lambda x: ensure_aware_utc(x.uploaded_at) or datetime.max.replace(tzinfo=timezone.utc))[:4]
    awaiting_review: List[VerifierAwaitingItem] = []
    for d in oldest_open:
        ftc = (
            db.query(DocumentField)
            .filter(
                DocumentField.document_id == d.id,
                or_(
                    DocumentField.requires_human_review == True,
                    DocumentField.ocr_confidence < 0.40,
                ),
            )
            .count()
        )
        ocr_row = db.query(OCRResult).filter(OCRResult.document_id == d.id).first()
        awaiting_review.append(
            VerifierAwaitingItem(
                id=d.id,
                document_type=d.document_type,
                original_filename=d.original_filename,
                uploaded_at=d.uploaded_at,
                uploader_name=d.uploaded_by.full_name if d.uploaded_by else None,
                uploaded_by_employee_id=d.uploaded_by.employee_id if d.uploaded_by else None,
                fields_to_check=ftc,
                overall_confidence=ocr_row.overall_confidence if ocr_row else None,
                claimed_by_me=(d.assigned_verifier_id == user_id),
            )
        )

    return VerifierAnalyticsResponse(
        total_assigned=assigned_to_me,
        assigned_to_me=assigned_to_me,
        pending_verification=pending_verification,
        verified_documents=verified_count,
        verified=verified_count,
        documents_requiring_correction=needs_correction,
        needs_correction=needs_correction,
        processed_today=processed_today,
        average_verification_time_seconds=avg_seconds,
        average_verification_time_formatted=formatted_time,
        verified_per_day=verified_per_day,
        status_breakdown=status_breakdown,
        awaiting_review=awaiting_review,
        timezone=settings.APP_TIMEZONE,
    )


@router.get("/verifier/history", response_model=VerifierHistoryResponse)
def get_verifier_history(
    q: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    status: Optional[str] = Query(None),
    uploaded_by: Optional[str] = Query(None),
    uploader_code: Optional[str] = Query(None),
    document_id: Optional[str] = Query(None),
    scope: str = Query("mine"),
    sort_by: str = Query("completed_at"),
    sort_dir: str = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_employee: Employee = Depends(require_verifier),
    db: Session = Depends(get_db),
):
    """Retrieve verification history.
    When scope='all', returns documents across ALL uploaders and verifiers including
    pending, verified, sent-back, and rejected records.
    Default scope='mine' returns records acted on by the current verifier.
    """
    tz = get_app_tz()
    user_id = current_employee.id
    scope_all = (scope or "mine").strip().lower() == "all"

    acted_actions = ["VERIFY", "VERIFIED", "SUBMITTED", "SUBMIT_VERIFICATION", "NOT_ON_DOCUMENT", "RETURN_REPROCESS", "REQUEST_CLEARER_SCAN"]
    hist_query = db.query(VerificationHistory).filter(
        VerificationHistory.action.in_(acted_actions)
    )
    if not scope_all:
        hist_query = hist_query.filter(VerificationHistory.verifier_id == user_id)
    hist_rows = hist_query.order_by(desc(VerificationHistory.created_at)).all()

    latest_action_by_doc = {}
    for row in hist_rows:
        if row.document_id not in latest_action_by_doc:
            latest_action_by_doc[row.document_id] = row

    if scope_all:
        docs = db.query(Document).all()
        if not docs:
            return VerifierHistoryResponse(total=0, items=[], page=page, page_size=page_size, uploader_options=[])
    else:
        verified_by_me_ids = {
            r[0]
            for r in db.query(Document.id)
            .filter(
                Document.assigned_verifier_id == user_id,
                Document.processing_status == ProcessingStatus.VERIFIED,
            )
            .all()
        }

        candidate_ids = set(latest_action_by_doc.keys()) | verified_by_me_ids
        if not candidate_ids:
            return VerifierHistoryResponse(total=0, items=[], page=page, page_size=page_size, uploader_options=[])

        docs = db.query(Document).filter(Document.id.in_(candidate_ids)).all()

    q_clean = (q or document_id or "").strip().lower() or None
    up_clean = (uploaded_by or uploader_code or "").strip()
    if up_clean.lower() == "all":
        up_clean = ""
    status_clean = (status or "all").strip().lower()

    uploader_options = sorted({
        d.uploaded_by.employee_id
        for d in docs
        if d.uploaded_by and d.uploaded_by.employee_id
    })

    matched_items: List[VerifierHistoryItem] = []
    for d in docs:
        proc_val = d.processing_status.value if hasattr(d.processing_status, "value") else str(d.processing_status)
        ver_val = d.verification_status.value if hasattr(d.verification_status, "value") else str(d.verification_status)
        act_row = latest_action_by_doc.get(d.id)

        # Determine outcome status
        if d.processing_status == ProcessingStatus.VERIFIED:
            history_status = "verified"
            completed_dt = get_verified_timestamp(db, d)
        elif d.processing_status == ProcessingStatus.REUPLOAD_REQUIRED or (
            act_row and act_row.action in ("RETURN_REPROCESS", "REQUEST_CLEARER_SCAN")
        ):
            history_status = "sent_back"
            completed_dt = ensure_aware_utc(act_row.created_at) if act_row else ensure_aware_utc(d.updated_at or d.uploaded_at)
        elif scope_all and (
            d.processing_status == ProcessingStatus.PROCESSING_FAILED
            or d.verification_status == VerificationStatus.FAILED
        ):
            history_status = "rejected"
            completed_dt = ensure_aware_utc(d.updated_at or d.uploaded_at)
        elif scope_all:
            history_status = "pending"
            completed_dt = ensure_aware_utc(d.updated_at or d.uploaded_at)
        else:
            # Default scope='mine': exclude anything that didn't end in verified or sent_back
            continue

        # Status filter
        if status_clean and status_clean != "all":
            if status_clean in ("verified",):
                if history_status != "verified":
                    continue
            elif status_clean in ("sent_back", "returned"):
                if history_status != "sent_back":
                    continue
            elif status_clean in ("rejected", "failed"):
                if history_status != "rejected":
                    continue
            elif status_clean in ("pending",):
                if history_status != "pending":
                    continue
            else:
                if proc_val.lower() != status_clean and ver_val.lower() != status_clean:
                    continue

        emp_code = d.uploaded_by.employee_id if d.uploaded_by else None
        if up_clean and (not emp_code or emp_code.lower() != up_clean.lower()):
            continue

        if q_clean and (q_clean not in (d.original_filename or "").lower()) and (q_clean not in str(d.id).lower()):
            continue

        if completed_dt is not None:
            comp_ist_date = completed_dt.astimezone(tz).date()
            if date_from and comp_ist_date < date_from:
                continue
            if date_to and comp_ist_date > date_to:
                continue
        elif date_from or date_to:
            continue

        verifier_name, verifier_emp_id = get_verifier_identity(db, d, act_row)
        matched_items.append(
            VerifierHistoryItem(
                document_id=d.id,
                document_type=d.document_type,
                original_filename=d.original_filename,
                upload_date=d.uploaded_at,
                completed_date=completed_dt,
                verification_date=completed_dt,
                verification_status=ver_val,
                processing_status=proc_val,
                history_status=history_status,
                uploader_name=d.uploaded_by.full_name if d.uploaded_by else None,
                uploader_employee_id=emp_code,
                verifier_name=verifier_name,
                verifier_employee_id=verifier_emp_id,
            )
        )

    reverse = (sort_dir or "desc").lower() != "asc"
    if sort_by == "uploaded_at":
        matched_items.sort(key=lambda x: ensure_aware_utc(x.upload_date) or datetime.min.replace(tzinfo=timezone.utc), reverse=reverse)
    elif sort_by == "filename":
        matched_items.sort(key=lambda x: (x.original_filename or "").lower(), reverse=reverse)
    else:
        matched_items.sort(key=lambda x: ensure_aware_utc(x.completed_date) or datetime.min.replace(tzinfo=timezone.utc), reverse=reverse)

    total = len(matched_items)
    start = (page - 1) * page_size
    paged = matched_items[start : start + page_size]

    return VerifierHistoryResponse(
        total=total,
        items=paged,
        page=page,
        page_size=page_size,
        uploader_options=uploader_options,
    )
