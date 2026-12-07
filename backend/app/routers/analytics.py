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
from backend.app.models.verification_history import VerificationHistory
from backend.app.schemas.document import (
    DailyUploadCount,
    UploaderAnalyticsResponse,
    VerifierAnalyticsResponse,
    VerifierHistoryResponse,
    VerifierHistoryItem,
)
from backend.app.routers.auth import require_uploader, require_verifier
from backend.app.services.status_service import (
    get_app_tz,
    ensure_aware_utc,
    get_ist_period_starts,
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
    """Retrieve actual database analytics for the Verifier dashboard.
    Only real database counts; no fake numbers.
    """
    now = datetime.now(timezone.utc)
    today_start = datetime.combine(now.date(), time.min, tzinfo=timezone.utc)

    # 1. Total documents assigned to any verifier or current verifier
    total_assigned = db.query(Document).filter(Document.assigned_verifier_id.isnot(None)).count()

    # 2. Documents pending verification
    pending_verification = (
        db.query(Document)
        .filter(
            Document.processing_status.in_([
                ProcessingStatus.PENDING_VERIFICATION,
                ProcessingStatus.UNDER_VERIFICATION,
                ProcessingStatus.EXTRACTION_COMPLETED,
            ])
        )
        .count()
    )

    # 3. Verified documents
    verified_documents = (
        db.query(Document)
        .filter(Document.verification_status == VerificationStatus.VERIFIED)
        .count()
    )

    # 4. Documents requiring correction
    # Definition: A document is defined as 'requiring correction' if at least one extracted
    # field has requires_human_review == True (due to OCR confidence < 40% or missing value),
    # or if a manual correction was already recorded (corrected_value is not None).
    subq_needs_correction = (
        db.query(DocumentField.document_id)
        .filter(
            or_(
                DocumentField.requires_human_review == True,
                DocumentField.ocr_confidence < 0.40,
                DocumentField.corrected_value.isnot(None),
            )
        )
        .distinct()
    )
    documents_requiring_correction = db.query(Document).filter(Document.id.in_(subq_needs_correction)).count()

    # 5. Processed today (documents verified or approved today)
    processed_today = (
        db.query(Document)
        .filter(
            Document.verification_status == VerificationStatus.VERIFIED,
            Document.updated_at >= today_start,
        )
        .count()
    )

    # 6. Average verification time (calculated when sufficient data exists)
    # Measured as time delta between claimed_at and updated_at on VERIFIED documents
    verified_docs = (
        db.query(Document)
        .filter(
            Document.verification_status == VerificationStatus.VERIFIED,
            Document.claimed_at.isnot(None),
            Document.updated_at.isnot(None),
        )
        .all()
    )

    durations = []
    for d in verified_docs:
        if d.claimed_at and d.updated_at and d.updated_at > d.claimed_at:
            delta = (d.updated_at - d.claimed_at).total_seconds()
            if delta > 0:
                durations.append(delta)

    if len(durations) >= 1:
        avg_seconds = round(sum(durations) / len(durations), 1)
        mins = int(avg_seconds // 60)
        secs = int(avg_seconds % 60)
        formatted_time = f"{mins}m {secs}s" if mins > 0 else f"{secs}s"
    else:
        avg_seconds = None
        formatted_time = None

    return VerifierAnalyticsResponse(
        total_assigned=total_assigned,
        pending_verification=pending_verification,
        verified_documents=verified_documents,
        documents_requiring_correction=documents_requiring_correction,
        processed_today=processed_today,
        average_verification_time_seconds=avg_seconds,
        average_verification_time_formatted=formatted_time,
    )

@router.get("/verifier/history", response_model=VerifierHistoryResponse)
def get_verifier_history(
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    status: Optional[str] = Query(None),
    uploader_code: Optional[str] = Query(None),
    document_id: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_employee: Employee = Depends(require_verifier),
    db: Session = Depends(get_db),
):
    """Retrieve verifier document history with filters:
    date, document status, uploading employee, and document ID.
    """
    query = db.query(Document)

    # Filter 1: Document ID (exact or prefix match)
    if document_id:
        query = query.filter(Document.id.ilike(f"{document_id.strip()}%"))

    # Filter 2: Document Status (processing_status or verification_status)
    if status:
        stat_clean = status.strip().upper()
        query = query.filter(
            or_(
                Document.processing_status == stat_clean,
                Document.verification_status == stat_clean,
            )
        )

    # Filter 3: Uploading Employee (by employee_id code)
    if uploader_code:
        query = query.join(Document.uploaded_by).filter(
            Employee.employee_id.ilike(f"%{uploader_code.strip()}%")
        )

    # Filter 4: Date Range (upload date)
    if date_from:
        dt_start = datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        query = query.filter(Document.uploaded_at >= dt_start)
    if date_to:
        dt_end = datetime.combine(date_to, time.max, tzinfo=timezone.utc)
        query = query.filter(Document.uploaded_at <= dt_end)

    total = query.count()
    docs = (
        query.order_by(desc(Document.uploaded_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items: List[VerifierHistoryItem] = []
    for d in docs:
        verifier_name = d.assigned_verifier.full_name if d.assigned_verifier else None
        uploader_name = d.uploaded_by.full_name if d.uploaded_by else None
        
        # Verification date is doc.updated_at if verified, or latest verification_history entry
        verif_date = None
        if d.verification_status == VerificationStatus.VERIFIED:
            verif_date = d.updated_at
        else:
            latest_hist = (
                db.query(VerificationHistory)
                .filter(VerificationHistory.document_id == d.id)
                .order_by(desc(VerificationHistory.created_at))
                .first()
            )
            if latest_hist:
                verif_date = latest_hist.created_at

        items.append(
            VerifierHistoryItem(
                document_id=d.id,
                original_filename=d.original_filename,
                upload_date=d.uploaded_at,
                verification_date=verif_date,
                verification_status=d.verification_status.value if hasattr(d.verification_status, "value") else str(d.verification_status),
                processing_status=d.processing_status.value if hasattr(d.processing_status, "value") else str(d.processing_status),
                assigned_verifier_id=d.assigned_verifier_id,
                assigned_verifier_name=verifier_name,
                uploader_name=uploader_name,
            )
        )

    return VerifierHistoryResponse(
        total=total,
        items=items,
        page=page,
        page_size=page_size,
    )
