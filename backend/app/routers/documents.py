import os
from datetime import date, datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import asc, desc, or_

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.employee import Employee, EmployeeRole
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.processing_job import ProcessingJob, JobStatus
from backend.app.schemas.document import (
    DocumentConfigResponse,
    DocumentUploadResponse,
    DocumentListResponse,
    DocumentListItem,
    DocumentDetailResponse,
    DocumentTimelineStep,
)
from backend.app.routers.auth import get_current_employee, require_uploader
from backend.app.services.validation_service import validate_document_file, ValidationError, ALLOWED_EXTENSIONS
from backend.app.services.storage_service import save_document_file, sanitize_filename
from backend.app.services.audit_service import log_audit
from backend.app.services.ocr_service import normalize_ocr_language
from backend.app.services.document_classifier import normalize_document_type, UPLOAD_DOCUMENT_TYPES
from backend.app.services.status_service import (
    resolve_lifecycle_status,
    get_verified_timestamp,
    get_verifier_identity,
    get_latest_failure_reason,
    build_uploader_timeline,
    ist_day_bounds,
    FAILED_PROCESSING_STATUSES,
    IN_PROGRESS_PROCESSING_STATUSES,
)
from backend.app.worker import wake_worker, retry_failed_job

router = APIRouter(prefix="/api/v1/documents", tags=["Documents"])


@router.get("/config", response_model=DocumentConfigResponse)
def get_upload_config(
    current_employee: Employee = Depends(get_current_employee),
):
    """Return shared upload validation limits, document types, and configured display timezone."""
    return DocumentConfigResponse(
        max_file_size_bytes=settings.MAX_FILE_SIZE_BYTES,
        allowed_extensions=sorted(ALLOWED_EXTENSIONS),
        min_image_width=settings.MIN_IMAGE_WIDTH,
        min_image_height=settings.MIN_IMAGE_HEIGHT,
        timezone=settings.APP_TIMEZONE,
        document_types=UPLOAD_DOCUMENT_TYPES,
    )


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    document_type: str = Form("RTC"),
    ocr_language: str = Form("ka+en"),
    current_employee: Employee = Depends(require_uploader),
    db: Session = Depends(get_db),
):
    """Upload a land record document (JPG, PNG, or PDF).
    Restricted strictly to authenticated employees with the UPLOADER role.
    """
    client_ip = request.client.host if request.client else "unknown"

    # Enforce supported document types from single backend list
    try:
        doc_type_clean = normalize_document_type(document_type)
    except ValueError:
        allowed_ids = [item["id"] for item in UPLOAD_DOCUMENT_TYPES]
        quoted_ids = ", ".join(f"'{tid}'" for tid in allowed_ids[:-1]) + f", and '{allowed_ids[-1]}'"
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": "INVALID_DOCUMENT_TYPE",
                "message_en": f"Only {quoted_ids} documents are supported.",
                "message_ka": f"ಕೇವಲ {quoted_ids} ದಾಖಲೆಗಳನ್ನು ಮಾತ್ರ ಬೆಂಬಲಿಸಲಾಗುತ್ತದೆ.",
            },
        )

    try:
        normalized_ocr_lang = normalize_ocr_language(ocr_language)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": "INVALID_OCR_LANGUAGE",
                "message_en": "Unsupported OCR language. Choose 'en', 'ka', or 'ka+en'.",
                "message_ka": "ಬೆಂಬಲಿಸದ ಒಸಿಆರ್ ಭಾಷೆ. 'en', 'ka', ಅಥವಾ 'ka+en' ಆಯ್ಕೆಮಾಡಿ.",
            },
        )

    # Read uploaded bytes
    content = await file.read()
    orig_filename = sanitize_filename(file.filename or "unknown.pdf")

    # 1. Validation phase
    try:
        mime_type, ext = validate_document_file(content, orig_filename)
    except ValidationError as ve:
        log_audit(
            db=db,
            action="DOCUMENT_UPLOAD_FAILED",
            employee_id=current_employee.id,
            employee_code_attempted=current_employee.employee_id,
            ip_address=client_ip,
            details={
                "filename": orig_filename,
                "error_code": ve.error_code,
                "reason": ve.details,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=ve.to_dict(),
        )

    # 2. Storage phase: Save file securely outside public directory
    try:
        storage_path, file_hash, file_size = save_document_file(content, orig_filename)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error_code": "STORAGE_ERROR", "message_en": "Failed to persist document to storage.", "details": str(e)},
        )

    # 3. Persistence phase: Record in PostgreSQL with OCR_PENDING and verification NOT_STARTED
    doc = Document(
        document_type=doc_type_clean,
        original_filename=orig_filename,
        storage_path=storage_path,
        file_hash=file_hash,
        mime_type=mime_type,
        file_size=file_size,
        uploaded_by_id=current_employee.id,
        processing_status=ProcessingStatus.OCR_PENDING,
        verification_status=VerificationStatus.NOT_STARTED,
    )
    db.add(doc)
    db.flush()

    # 4. Enqueue background processing job
    job = ProcessingJob(
        document_id=doc.id,
        status=JobStatus.PENDING,
        attempts=0,
    )
    db.add(job)
    db.commit()
    db.refresh(doc)

    # 5. Audit log successful upload
    log_audit(
        db=db,
        action="DOCUMENT_UPLOADED",
        employee_id=current_employee.id,
        employee_code_attempted=current_employee.employee_id,
        ip_address=client_ip,
        details={
            "document_id": doc.id,
            "filename": orig_filename,
            "file_size": file_size,
            "file_hash": file_hash,
            "mime_type": mime_type,
            "initial_status": doc.processing_status.value,
            "ocr_language": normalized_ocr_lang,
        },
    )

    wake_worker()

    resolved = resolve_lifecycle_status(doc)
    return DocumentUploadResponse(
        id=doc.id,
        document_type=doc.document_type,
        original_filename=doc.original_filename,
        file_size=doc.file_size,
        file_hash=doc.file_hash,
        processing_status=doc.processing_status,
        verification_status=VerificationStatus(resolved["verification_status"]),
        lifecycle_status=resolved["lifecycle_status"],
        badge_status=resolved["badge_status"],
        status_group=resolved["status_group"],
        uploaded_at=doc.uploaded_at,
    )


@router.get("", response_model=DocumentListResponse)
def list_documents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: Optional[str] = Query(None, alias="status"),
    status_group: Optional[str] = Query(None),
    document_type: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    q: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("uploaded"),
    sort_dir: str = Query("desc"),
    current_employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
):
    """List documents with filtering, IST date range, sorting, and pagination.
    Uploaders see only their own uploads; Verifiers see all documents.
    """
    query = db.query(Document)

    # Role-based restriction: Uploaders only see documents they uploaded
    if current_employee.role == EmployeeRole.UPLOADER:
        query = query.filter(Document.uploaded_by_id == current_employee.id)

    if status_filter:
        query = query.filter(Document.processing_status == status_filter)

    if status_group:
        grp = status_group.strip().lower()
        if grp == "verified":
            query = query.filter(
                or_(
                    Document.processing_status == ProcessingStatus.VERIFIED,
                    Document.verification_status == VerificationStatus.VERIFIED,
                )
            )
        elif grp == "attention":
            query = query.filter(
                or_(
                    Document.processing_status.in_(list(FAILED_PROCESSING_STATUSES)),
                    Document.verification_status == VerificationStatus.FAILED,
                )
            )
        elif grp == "in_progress":
            query = query.filter(
                Document.processing_status.in_(list(IN_PROGRESS_PROCESSING_STATUSES)),
                Document.verification_status != VerificationStatus.VERIFIED,
                Document.verification_status != VerificationStatus.FAILED,
            )

    if document_type and document_type.strip().upper() not in ("", "ALL"):
        query = query.filter(Document.document_type == document_type.strip().upper())

    if date_from:
        start_utc, _ = ist_day_bounds(date_from)
        query = query.filter(Document.uploaded_at >= start_utc)
    if date_to:
        _, end_utc = ist_day_bounds(date_to)
        query = query.filter(Document.uploaded_at <= end_utc)

    term = (q if q is not None else search) or ""
    term = term.strip()
    if term:
        query = query.filter(
            or_(
                Document.original_filename.ilike(f"%{term}%"),
                Document.id.ilike(f"{term}%"),
            )
        )

    sort_col_map = {
        "name": Document.original_filename,
        "uploaded": Document.uploaded_at,
        "verified": Document.updated_at,
        "size": Document.file_size,
        "status": Document.processing_status,
    }
    sort_col = sort_col_map.get(sort_by.strip().lower(), Document.uploaded_at)
    order_fn = asc if sort_dir.strip().lower() == "asc" else desc

    total = query.count()
    items = (
        query.order_by(order_fn(sort_col), desc(Document.uploaded_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    is_uploader = current_employee.role == EmployeeRole.UPLOADER
    result_items = []
    for d in items:
        resolved = resolve_lifecycle_status(d)
        verified_at = get_verified_timestamp(db, d)
        failure_msg = get_latest_failure_reason(db, d)
        verifier_name, verifier_emp_id = (
            (None, None) if is_uploader else get_verifier_identity(db, d)
        )

        result_items.append(
            DocumentListItem(
                id=d.id,
                document_type=d.document_type,
                original_filename=d.original_filename,
                file_size=d.file_size,
                processing_status=d.processing_status,
                verification_status=VerificationStatus(resolved["verification_status"]),
                lifecycle_status=resolved["lifecycle_status"],
                badge_status=resolved["badge_status"],
                status_group=resolved["status_group"],
                uploaded_at=d.uploaded_at,
                verified_at=verified_at,
                failure_message_en=failure_msg["en"] if failure_msg else None,
                failure_message_ka=failure_msg["ka"] if failure_msg else None,
                uploader_name=d.uploaded_by.full_name if d.uploaded_by else "Unknown",
                uploaded_by_employee_id=d.uploaded_by.employee_id if d.uploaded_by else None,
                assigned_verifier_id=None if is_uploader else d.assigned_verifier_id,
                assigned_verifier_name=(
                    None if is_uploader else (d.assigned_verifier.full_name if d.assigned_verifier else None)
                ),
                assigned_verifier_employee_id=(
                    None if is_uploader else (d.assigned_verifier.employee_id if d.assigned_verifier else None)
                ),
                verifier_name=verifier_name,
                verifier_employee_id=verifier_emp_id,
            )
        )

    return DocumentListResponse(
        total=total,
        items=result_items,
        page=page,
        page_size=page_size,
    )


@router.get("/{document_id}", response_model=DocumentDetailResponse)
def get_document(
    document_id: str,
    current_employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
):
    """Get metadata and lifecycle timeline for a single document.
    Excludes extracted land-record values, verifier identity, and raw stack traces.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    if current_employee.role == EmployeeRole.UPLOADER and doc.uploaded_by_id != current_employee.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this document")

    resolved = resolve_lifecycle_status(doc)
    verified_at = get_verified_timestamp(db, doc)
    failure_msg = get_latest_failure_reason(db, doc)
    timeline = [
        DocumentTimelineStep(
            key=step["key"],
            state=step["state"],
            timestamp=step["timestamp"],
        )
        for step in build_uploader_timeline(db, doc)
    ]

    return DocumentDetailResponse(
        id=doc.id,
        document_type=doc.document_type,
        original_filename=doc.original_filename,
        file_size=doc.file_size,
        mime_type=doc.mime_type,
        lifecycle_status=resolved["lifecycle_status"],
        badge_status=resolved["badge_status"],
        status_group=resolved["status_group"],
        processing_status=doc.processing_status,
        verification_status=VerificationStatus(resolved["verification_status"]),
        uploaded_at=doc.uploaded_at,
        verified_at=verified_at,
        uploader_name=doc.uploaded_by.full_name if doc.uploaded_by else "Unknown",
        uploaded_by_employee_id=doc.uploaded_by.employee_id if doc.uploaded_by else None,
        failure_message_en=failure_msg["en"] if failure_msg else None,
        failure_message_ka=failure_msg["ka"] if failure_msg else None,
        timeline=timeline,
    )


@router.get("/{document_id}/file")
def get_document_file(
    document_id: str,
    current_employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
):
    """Secure, authenticated file download/view endpoint.
    Uploaders can only view their own uploads. Verifiers can view any document.
    No public access allowed.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    if current_employee.role == EmployeeRole.UPLOADER and doc.uploaded_by_id != current_employee.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: You do not have permission to view this document",
        )

    if not os.path.exists(doc.storage_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document file not found on storage server",
        )

    return FileResponse(
        path=doc.storage_path,
        media_type=doc.mime_type,
        filename=doc.original_filename,
        content_disposition_type="inline",
    )


@router.post("/{document_id}/retry")
def retry_document_ocr(
    document_id: str,
    current_employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
):
    """Safely re-queue a failed document for OCR processing."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    if current_employee.role == EmployeeRole.UPLOADER and doc.uploaded_by_id != current_employee.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this document")

    if doc.processing_status != ProcessingStatus.PROCESSING_FAILED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Document is in status '{doc.processing_status.value}' and cannot be retried.",
        )

    job = retry_failed_job(db, document_id, force=True)
    if not job:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Could not enqueue retry job.")

    return {
        "document_id": doc.id,
        "job_id": job.id,
        "processing_status": ProcessingStatus.OCR_PENDING.value,
        "job_status": job.status.value,
    }
