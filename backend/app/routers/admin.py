from datetime import date, datetime, timezone
from typing import Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.document_field import DocumentField
from backend.app.models.employee import Employee, EmployeeRole
from backend.app.models.verification_history import VerificationHistory
from backend.app.routers.auth import require_admin
from backend.app.schemas.admin import (
    AdminDocumentDetailResponse,
    AdminDocumentFieldItem,
    AdminDocumentItem,
    AdminDocumentListResponse,
    AdminEmployeeOption,
    AdminOverviewResponse,
    AdminUploaderActivity,
    AdminVerificationHistoryEntry,
    AdminVerifierActivity,
)
from backend.app.services.status_service import (
    FAILED_PROCESSING_STATUSES,
    ensure_aware_utc,
    get_latest_failure_reason,
    get_verified_timestamp,
    get_verifier_identity,
    ist_day_bounds,
    resolve_lifecycle_status,
)

router = APIRouter(prefix="/api/v1/admin", tags=["Admin"])

_PROCESSED_STATUSES = {
    ProcessingStatus.EXTRACTION_COMPLETED.value,
    ProcessingStatus.PENDING_VERIFICATION.value,
    ProcessingStatus.UNDER_VERIFICATION.value,
    ProcessingStatus.VERIFIED.value,
}
_PENDING_VERIFICATION_STATUSES = {
    ProcessingStatus.EXTRACTION_COMPLETED.value,
    ProcessingStatus.PENDING_VERIFICATION.value,
    ProcessingStatus.UNDER_VERIFICATION.value,
}
_PROCESSING_STATUSES = {
    ProcessingStatus.VALIDATING.value,
    ProcessingStatus.OCR_PENDING.value,
    ProcessingStatus.OCR_PROCESSING.value,
}


def _resolve_admin_status(doc: Document) -> str:
    """Map document processing/verification states into one of 5 admin status labels."""
    resolved = resolve_lifecycle_status(doc)
    proc = resolved["lifecycle_status"]
    ver = resolved["verification_status"]

    if proc == ProcessingStatus.VERIFIED.value or ver == VerificationStatus.VERIFIED.value:
        return "VERIFIED"
    if proc in FAILED_PROCESSING_STATUSES or ver == VerificationStatus.FAILED.value:
        return "REJECTED"
    if proc in _PENDING_VERIFICATION_STATUSES:
        return "PENDING"
    if proc in _PROCESSING_STATUSES:
        return "PROCESSING"
    return "UPLOADED"


@router.get("/overview", response_model=AdminOverviewResponse)
def get_admin_overview(
    current_employee: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Return system-wide document statistics and uploader/verifier activity for Admin."""
    docs = db.query(Document).all()
    employees = db.query(Employee).order_by(Employee.employee_id).all()

    doc_type_counts: Dict[str, int] = {
        "RTC": 0,
        "CADASTRAL_MAP": 0,
        "AGREEMENT_OF_SALE": 0,
    }
    status_counts: Dict[str, int] = {
        "UPLOADED": 0,
        "PROCESSING": 0,
        "PENDING": 0,
        "VERIFIED": 0,
        "REJECTED": 0,
    }

    total_processed = 0
    total_verified = 0
    total_pending = 0
    total_rejected = 0
    total_processing = 0

    for d in docs:
        dtype = (d.document_type or "RTC").upper()
        doc_type_counts[dtype] = doc_type_counts.get(dtype, 0) + 1

        resolved = resolve_lifecycle_status(d)
        proc = resolved["lifecycle_status"]
        admin_stat = _resolve_admin_status(d)
        status_counts[admin_stat] = status_counts.get(admin_stat, 0) + 1

        if proc in _PROCESSED_STATUSES:
            total_processed += 1
        if admin_stat == "VERIFIED":
            total_verified += 1
        elif admin_stat == "PENDING":
            total_pending += 1
        elif admin_stat == "REJECTED":
            total_rejected += 1
        elif admin_stat == "PROCESSING":
            total_processing += 1

    # Uploader activity metrics
    uploader_map: Dict[str, AdminUploaderActivity] = {}
    uploader_options: List[AdminEmployeeOption] = []
    verifier_map: Dict[str, AdminVerifierActivity] = {}
    verifier_options: List[AdminEmployeeOption] = []

    for emp in employees:
        opt = AdminEmployeeOption(
            id=emp.id,
            employee_id=emp.employee_id,
            full_name=emp.full_name,
            role=emp.role.value if hasattr(emp.role, "value") else str(emp.role),
            status=emp.status.value if hasattr(emp.status, "value") else str(emp.status),
        )
        if emp.role == EmployeeRole.UPLOADER:
            uploader_options.append(opt)
            uploader_map[emp.id] = AdminUploaderActivity(
                id=emp.id,
                employee_id=emp.employee_id,
                full_name=emp.full_name,
                status=opt.status,
            )
        elif emp.role == EmployeeRole.VERIFIER:
            verifier_options.append(opt)
            verifier_map[emp.id] = AdminVerifierActivity(
                id=emp.id,
                employee_id=emp.employee_id,
                full_name=emp.full_name,
                status=opt.status,
            )

    for d in docs:
        admin_stat = _resolve_admin_status(d)
        up_entry = uploader_map.get(d.uploaded_by_id)
        if up_entry:
            up_entry.total_uploaded += 1
            if admin_stat == "VERIFIED":
                up_entry.verified_count += 1
            elif admin_stat == "PENDING":
                up_entry.pending_count += 1
            elif admin_stat == "REJECTED":
                up_entry.rejected_count += 1
            up_ts = ensure_aware_utc(d.uploaded_at)
            if up_ts and (up_entry.last_upload_at is None or up_ts > up_entry.last_upload_at):
                up_entry.last_upload_at = up_ts

        if d.assigned_verifier_id and d.assigned_verifier_id in verifier_map:
            vr_entry = verifier_map[d.assigned_verifier_id]
            if admin_stat == "PENDING":
                vr_entry.currently_assigned += 1
            elif admin_stat == "VERIFIED":
                vr_entry.verified_count += 1
                ver_ts = get_verified_timestamp(db, d)
                if ver_ts and (vr_entry.last_activity_at is None or ver_ts > vr_entry.last_activity_at):
                    vr_entry.last_activity_at = ver_ts

    # Include sent-back / historical verifier actions from VerificationHistory
    hist_rows = (
        db.query(VerificationHistory)
        .order_by(desc(VerificationHistory.created_at))
        .all()
    )
    sent_back_pairs = set()
    for row in hist_rows:
        vr_entry = verifier_map.get(row.verifier_id)
        if not vr_entry:
            continue
        ts = ensure_aware_utc(row.created_at)
        if ts and (vr_entry.last_activity_at is None or ts > vr_entry.last_activity_at):
            vr_entry.last_activity_at = ts
        if row.action in ("RETURN_REPROCESS", "REQUEST_CLEARER_SCAN"):
            sent_back_pairs.add((row.verifier_id, row.document_id))

    for verifier_id, _ in sent_back_pairs:
        if verifier_id in verifier_map:
            verifier_map[verifier_id].sent_back_count += 1

    return AdminOverviewResponse(
        total_uploaded=len(docs),
        total_processed=total_processed,
        total_verified=total_verified,
        total_pending_verification=total_pending,
        total_rejected=total_rejected,
        total_processing=total_processing,
        document_type_counts=doc_type_counts,
        status_counts=status_counts,
        uploader_activity=list(uploader_map.values()),
        verifier_activity=list(verifier_map.values()),
        uploaders=uploader_options,
        verifiers=verifier_options,
        timezone=settings.APP_TIMEZONE,
    )


@router.get("/documents", response_model=AdminDocumentListResponse)
def list_admin_documents(
    q: Optional[str] = Query(None),
    uploader: Optional[str] = Query(None),
    verifier: Optional[str] = Query(None),
    document_type: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    sort_by: str = Query("uploaded_at"),
    sort_dir: str = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_employee: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """List all system documents across all uploaders and verifiers with filtering and search."""
    query = db.query(Document)

    if document_type and document_type.strip().lower() not in ("", "all"):
        query = query.filter(Document.document_type == document_type.strip().upper())

    if date_from:
        start_utc, _ = ist_day_bounds(date_from)
        query = query.filter(Document.uploaded_at >= start_utc)
    if date_to:
        _, end_utc = ist_day_bounds(date_to)
        query = query.filter(Document.uploaded_at <= end_utc)

    docs = query.order_by(desc(Document.uploaded_at)).all()

    # Map latest verifier history actor per document for fallback lookups
    all_hist = db.query(VerificationHistory).order_by(desc(VerificationHistory.created_at)).all()
    latest_action_by_doc: Dict[str, VerificationHistory] = {}
    verifiers_by_doc: Dict[str, set] = {}
    for row in all_hist:
        if row.action in (
            "VERIFY",
            "VERIFIED",
            "SUBMITTED",
            "SUBMIT_VERIFICATION",
            "NOT_ON_DOCUMENT",
            "RETURN_REPROCESS",
            "REQUEST_CLEARER_SCAN",
        ):
            if row.document_id not in latest_action_by_doc:
                latest_action_by_doc[row.document_id] = row
        if row.verifier:
            verifiers_by_doc.setdefault(row.document_id, set()).add(row.verifier.employee_id.lower())
            verifiers_by_doc.setdefault(row.document_id, set()).add(row.verifier.id.lower())

    q_clean = (q or "").strip().lower()
    up_clean = (uploader or "").strip().lower()
    if up_clean == "all":
        up_clean = ""
    vr_clean = (verifier or "").strip().lower()
    if vr_clean == "all":
        vr_clean = ""
    stat_clean = (status_filter or "").strip().upper()
    if stat_clean == "ALL":
        stat_clean = ""

    matched: List[AdminDocumentItem] = []
    for d in docs:
        resolved = resolve_lifecycle_status(d)
        proc_val = resolved["lifecycle_status"]
        ver_val = resolved["verification_status"]
        admin_stat = _resolve_admin_status(d)

        up_emp_id = d.uploaded_by.employee_id if d.uploaded_by else ""
        up_name = d.uploaded_by.full_name if d.uploaded_by else "Unknown"

        act_row = latest_action_by_doc.get(d.id)
        vr_name, vr_emp_id = get_verifier_identity(db, d, act_row)
        ass_name = d.assigned_verifier.full_name if d.assigned_verifier else None
        ass_emp_id = d.assigned_verifier.employee_id if d.assigned_verifier else None
        verified_at = get_verified_timestamp(db, d)
        failure_msg = get_latest_failure_reason(db, d)

        if up_clean and up_emp_id.lower() != up_clean and d.uploaded_by_id.lower() != up_clean:
            continue

        if vr_clean:
            doc_vr_tokens = set(verifiers_by_doc.get(d.id, set()))
            if ass_emp_id:
                doc_vr_tokens.add(ass_emp_id.lower())
            if d.assigned_verifier_id:
                doc_vr_tokens.add(d.assigned_verifier_id.lower())
            if vr_emp_id:
                doc_vr_tokens.add(vr_emp_id.lower())
            if vr_clean not in doc_vr_tokens:
                continue

        if stat_clean and admin_stat != stat_clean and proc_val.upper() != stat_clean:
            continue

        if q_clean:
            haystack = " ".join([
                str(d.id or ""),
                d.original_filename or "",
                up_emp_id,
                up_name,
                vr_emp_id or "",
                vr_name or "",
                ass_emp_id or "",
                ass_name or "",
            ]).lower()
            if q_clean not in haystack:
                continue

        matched.append(
            AdminDocumentItem(
                id=d.id,
                document_type=d.document_type,
                original_filename=d.original_filename,
                file_size=d.file_size,
                processing_status=proc_val,
                verification_status=ver_val,
                admin_status=admin_stat,
                uploaded_by_id=d.uploaded_by_id,
                uploader_name=up_name,
                uploader_employee_id=up_emp_id or "Unknown",
                uploaded_at=d.uploaded_at,
                assigned_verifier_id=d.assigned_verifier_id,
                assigned_verifier_name=ass_name,
                assigned_verifier_employee_id=ass_emp_id,
                verifier_name=vr_name,
                verifier_employee_id=vr_emp_id,
                verified_at=verified_at,
                failure_reason=failure_msg["en"] if failure_msg else None,
            )
        )

    reverse = (sort_dir or "desc").lower() != "asc"
    if sort_by == "verified_at":
        matched.sort(
            key=lambda x: ensure_aware_utc(x.verified_at) or datetime.min.replace(tzinfo=timezone.utc),
            reverse=reverse,
        )
    elif sort_by == "filename":
        matched.sort(key=lambda x: (x.original_filename or "").lower(), reverse=reverse)
    elif sort_by == "status":
        matched.sort(key=lambda x: x.admin_status, reverse=reverse)
    else:
        matched.sort(
            key=lambda x: ensure_aware_utc(x.uploaded_at) or datetime.min.replace(tzinfo=timezone.utc),
            reverse=reverse,
        )

    total = len(matched)
    start = (page - 1) * page_size
    paged = matched[start : start + page_size]
    return AdminDocumentListResponse(total=total, items=paged, page=page, page_size=page_size)


@router.get("/documents/{document_id}", response_model=AdminDocumentDetailResponse)
def get_admin_document_detail(
    document_id: str,
    current_employee: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Retrieve full metadata, extracted fields, and verification history for a document."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    resolved = resolve_lifecycle_status(doc)
    admin_stat = _resolve_admin_status(doc)
    verified_at = get_verified_timestamp(db, doc)
    failure_msg = get_latest_failure_reason(db, doc)

    history_rows = (
        db.query(VerificationHistory)
        .filter(VerificationHistory.document_id == doc.id)
        .order_by(desc(VerificationHistory.created_at))
        .all()
    )
    vr_name, vr_emp_id = get_verifier_identity(db, doc, history_rows[0] if history_rows else None)

    fields_rows = db.query(DocumentField).filter(DocumentField.document_id == doc.id).all()
    fields = [
        AdminDocumentFieldItem(
            id=f.id,
            field_key=f.field_key,
            extracted_value=f.extracted_value,
            normalized_value=f.normalized_value,
            corrected_value=f.corrected_value,
            ocr_confidence=float(f.ocr_confidence or 0.0),
            validation_confidence=float(f.validation_confidence or 0.0),
            requires_human_review=bool(f.requires_human_review),
            page_number=int(f.page_number or 1),
        )
        for f in fields_rows
    ]

    history_entries = [
        AdminVerificationHistoryEntry(
            id=h.id,
            verifier_id=h.verifier_id,
            verifier_name=h.verifier.full_name if h.verifier else "Unknown",
            verifier_employee_id=h.verifier.employee_id if h.verifier else None,
            field_key=h.field_key,
            previous_value=h.previous_value,
            new_value=h.new_value,
            action=h.action,
            remarks=h.remarks,
            created_at=h.created_at,
        )
        for h in history_rows
    ]

    return AdminDocumentDetailResponse(
        id=doc.id,
        document_type=doc.document_type,
        original_filename=doc.original_filename,
        mime_type=doc.mime_type,
        file_size=doc.file_size,
        processing_status=resolved["lifecycle_status"],
        verification_status=resolved["verification_status"],
        admin_status=admin_stat,
        uploader_name=doc.uploaded_by.full_name if doc.uploaded_by else "Unknown",
        uploader_employee_id=doc.uploaded_by.employee_id if doc.uploaded_by else "Unknown",
        uploaded_at=doc.uploaded_at,
        assigned_verifier_name=doc.assigned_verifier.full_name if doc.assigned_verifier else None,
        assigned_verifier_employee_id=doc.assigned_verifier.employee_id if doc.assigned_verifier else None,
        claimed_at=doc.claimed_at,
        verifier_name=vr_name,
        verifier_employee_id=vr_emp_id,
        verified_at=verified_at,
        failure_reason=failure_msg["en"] if failure_msg else None,
        fields=fields,
        verification_history=history_entries,
    )
