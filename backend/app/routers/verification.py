import os
import io
from datetime import datetime, timezone
from typing import List, Optional
import pymupdf

from fastapi import APIRouter, Depends, HTTPException, status, Response, Request, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_

from backend.app.database import get_db
from backend.app.models.employee import Employee, EmployeeRole
from backend.app.models.document import Document, ProcessingStatus, VerificationStatus
from backend.app.models.processing_job import ProcessingJob, JobStatus
from backend.app.models.ocr_result import OCRResult
from backend.app.models.rtc_record import RTCRecord, RTCLandowner, RTCCrop
from backend.app.models.cadastral_map import CadastralMap, CadastralParcel
from backend.app.models.agreement_of_sale import AgreementOfSaleRecord
from backend.app.models.document_field import DocumentField
from backend.app.models.verification_history import VerificationHistory
from backend.app.routers.cadastral import _serialize_cadastral_map
from backend.app.services.cadastral_extraction_service import CADASTRAL_MANDATORY_FIELD_KEYS
from backend.app.services.agreement_extraction_service import (
    AGREEMENT_MANDATORY_FIELD_KEYS,
    associate_agreement_with_land_records,
)
from backend.app.schemas.verification import (
    VerificationQueueResponse,
    VerificationQueueItem,
    VerificationWorkspaceResponse,
    DocumentFieldDetail,
    VerificationSaveRequest,
    VerificationReturnRequest,
    VerificationClearerScanRequest,
)
from backend.app.routers.auth import require_verifier
from backend.app.services.audit_service import log_audit
from backend.app.services.status_service import get_verified_timestamp, get_verifier_identity
from backend.app.worker import wake_worker

router = APIRouter(prefix="/api/v1/verification", tags=["Verification"])

MANDATORY_FIELD_KEYS = {
    "survey_hissa",
    "landowners",
    "land_extent",
    "location",
    "mutation_number",
    "crops",
}

@router.get("/queue", response_model=VerificationQueueResponse)
def get_verification_queue(
    q: Optional[str] = Query(None),
    document_type: Optional[str] = Query(None),
    uploaded_by: Optional[str] = Query(None),
    claim_group: str = Query("all"),
    sort_by: str = Query("uploaded_at"),
    sort_dir: str = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_employee: Employee = Depends(require_verifier),
    db: Session = Depends(get_db),
):
    """Retrieve queue of documents awaiting or under verification for this verifier.
    Excludes failed documents and documents claimed by other verifiers.
    """
    base_docs = (
        db.query(Document)
        .filter(
            Document.processing_status.in_([
                ProcessingStatus.PENDING_VERIFICATION,
                ProcessingStatus.UNDER_VERIFICATION,
                ProcessingStatus.EXTRACTION_COMPLETED,
            ]),
            or_(
                Document.assigned_verifier_id.is_(None),
                Document.assigned_verifier_id == current_employee.id,
            ),
        )
        .all()
    )

    uploader_options = sorted({
        d.uploaded_by.employee_id
        for d in base_docs
        if d.uploaded_by and d.uploaded_by.employee_id
    })

    q_clean = q.strip().lower() if q else None
    type_clean = document_type.strip().upper() if document_type and document_type.strip().lower() != "all" else None
    up_clean = uploaded_by.strip() if uploaded_by and uploaded_by.strip().lower() != "all" else None
    claim_clean = claim_group.strip().lower() if claim_group else "all"

    items: List[VerificationQueueItem] = []
    for d in base_docs:
        claimed_by_me = d.assigned_verifier_id == current_employee.id
        if claim_clean == "mine" and not claimed_by_me:
            continue
        if claim_clean == "available" and claimed_by_me:
            continue
        if type_clean and d.document_type.upper() != type_clean:
            continue

        uploader_emp_id = d.uploaded_by.employee_id if d.uploaded_by else None
        if up_clean and uploader_emp_id != up_clean:
            continue

        if q_clean and (q_clean not in (d.original_filename or "").lower()) and (q_clean not in str(d.id).lower()):
            continue

        needs_review = (
            db.query(DocumentField)
            .filter(
                DocumentField.document_id == d.id,
                (DocumentField.requires_human_review == True) | (DocumentField.ocr_confidence < 0.40)
            )
            .count()
        )

        ocr_row = db.query(OCRResult).filter(OCRResult.document_id == d.id).first()
        overall_conf = ocr_row.overall_confidence if ocr_row else None

        verifier_name = d.assigned_verifier.full_name if d.assigned_verifier else None
        verifier_emp_id = d.assigned_verifier.employee_id if d.assigned_verifier else None
        uploader_name = d.uploaded_by.full_name if d.uploaded_by else None

        items.append(
            VerificationQueueItem(
                id=d.id,
                document_type=d.document_type,
                original_filename=d.original_filename,
                file_size=d.file_size,
                uploaded_at=d.uploaded_at,
                claimed_at=d.claimed_at,
                assigned_verifier_id=d.assigned_verifier_id,
                assigned_verifier_name=verifier_name,
                assigned_verifier_employee_id=verifier_emp_id,
                claimed_by_me=claimed_by_me,
                processing_status=d.processing_status.value if hasattr(d.processing_status, "value") else str(d.processing_status),
                verification_status=d.verification_status.value if hasattr(d.verification_status, "value") else str(d.verification_status),
                uploader_name=uploader_name,
                uploaded_by_employee_id=uploader_emp_id,
                overall_confidence=overall_conf,
                needs_review_count=needs_review,
                fields_to_check=needs_review,
            )
        )

    reverse = (sort_dir or "desc").lower() != "asc"
    if sort_by == "filename":
        items.sort(key=lambda x: (x.original_filename or "").lower(), reverse=reverse)
    elif sort_by == "fields_to_check":
        items.sort(key=lambda x: x.fields_to_check, reverse=reverse)
    elif sort_by == "confidence":
        items.sort(key=lambda x: x.overall_confidence if x.overall_confidence is not None else -1.0, reverse=reverse)
    else:
        items.sort(key=lambda x: x.uploaded_at, reverse=reverse)

    total = len(items)
    start = (page - 1) * page_size
    paged = items[start : start + page_size]

    return VerificationQueueResponse(
        total=total,
        items=paged,
        page=page,
        page_size=page_size,
        uploader_options=uploader_options,
    )

@router.post("/documents/{document_id}/claim")
def claim_document(
    document_id: str,
    request: Request,
    current_employee: Employee = Depends(require_verifier),
    db: Session = Depends(get_db),
):
    """Claim a document for verification.
    Prevents another verifier from editing if already claimed by someone else.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    client_ip = request.client.host if request.client else "unknown"

    # Claim conflict check: If claimed by another verifier, reject
    if doc.assigned_verifier_id and doc.assigned_verifier_id != current_employee.id:
        claimed_by = doc.assigned_verifier.full_name if doc.assigned_verifier else "another verifier"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "DOCUMENT_ALREADY_CLAIMED",
                "message_en": f"Document is already claimed and under review by {claimed_by}.",
                "message_ka": f"ಈ ದಾಖಲೆಯನ್ನು ಈಗಾಗಲೇ {claimed_by} ಪರಿಶೀಲನೆಗಾಗಿ ತೆಗೆದುಕೊಂಡಿದ್ದಾರೆ.",
                "assigned_verifier_id": doc.assigned_verifier_id,
            },
        )

    # Assign to current verifier
    doc.assigned_verifier_id = current_employee.id
    doc.claimed_at = datetime.now(timezone.utc)
    doc.processing_status = ProcessingStatus.UNDER_VERIFICATION
    doc.verification_status = VerificationStatus.UNDER_VERIFICATION
    db.commit()

    log_audit(
        db=db,
        action="DOCUMENT_CLAIMED",
        employee_id=current_employee.id,
        employee_code_attempted=current_employee.employee_id,
        ip_address=client_ip,
        details={"document_id": doc.id, "claimed_at": str(doc.claimed_at)},
    )

    return {
        "status": "CLAIMED",
        "document_id": doc.id,
        "assigned_verifier_id": current_employee.id,
        "assigned_verifier_name": current_employee.full_name,
    }

@router.get("/documents/{document_id}", response_model=VerificationWorkspaceResponse)
def get_verification_workspace(
    document_id: str,
    current_employee: Employee = Depends(require_verifier),
    db: Session = Depends(get_db),
):
    """Retrieve full data payload for verification workspace side-by-side view."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    # Determine page count
    page_count = 1
    if doc.mime_type == "application/pdf" and os.path.exists(doc.storage_path):
        try:
            pdf_doc = pymupdf.open(doc.storage_path)
            page_count = len(pdf_doc)
            pdf_doc.close()
        except Exception:
            page_count = 1

    # Fetch history first so we can detect fields explicitly marked NOT_ON_DOCUMENT
    history_db = (
        db.query(VerificationHistory)
        .filter(VerificationHistory.document_id == doc.id)
        .order_by(desc(VerificationHistory.created_at))
        .all()
    )
    latest_field_action = {}
    for h in history_db:
        if h.field_key and h.field_key not in latest_field_action:
            latest_field_action[h.field_key] = h.action

    # Fetch document fields
    fields_db = db.query(DocumentField).filter(DocumentField.document_id == doc.id).all()
    fields_res = [
        DocumentFieldDetail(
            id=f.id,
            field_key=f.field_key,
            extracted_value=f.extracted_value,
            normalized_value=f.normalized_value,
            corrected_value=f.corrected_value,
            not_on_document=(
                latest_field_action.get(f.field_key) == "NOT_ON_DOCUMENT"
                and f.corrected_value is None
            ),
            ocr_confidence=f.ocr_confidence or 0.0,
            validation_confidence=f.validation_confidence or 0.0,
            requires_human_review=f.requires_human_review,
            bbox=f.bbox,
            page_number=f.page_number or 1,
        )
        for f in fields_db
    ]

    # Fetch landowners
    rtc = db.query(RTCRecord).filter(RTCRecord.document_id == doc.id).first()
    landowners_res = []
    crops_res = []
    if rtc:
        for o in rtc.owners:
            landowners_res.append({
                "id": o.id,
                "owner_name": o.owner_name,
                "extent_acres": float(o.extent_acres) if o.extent_acres is not None else None,
                "extent_guntas": float(o.extent_guntas) if o.extent_guntas is not None else None,
                "sequence_no": o.sequence_no,
            })
        for c in rtc.crops:
            crops_res.append({
                "id": c.id,
                "crop_name": c.crop_name,
                "cultivated_acres": float(c.cultivated_acres) if c.cultivated_acres is not None else None,
                "cultivated_guntas": float(c.cultivated_guntas) if c.cultivated_guntas is not None else None,
                "season": c.season,
            })

    # Fetch cadastral map (if document_type == CADASTRAL_MAP)
    cadastral_res = None
    if doc.document_type == "CADASTRAL_MAP":
        cmap = db.query(CadastralMap).filter(CadastralMap.document_id == doc.id).first()
        if cmap:
            cadastral_res = _serialize_cadastral_map(cmap)

    agreement_res = None
    if doc.document_type == "AGREEMENT_OF_SALE":
        ag = db.query(AgreementOfSaleRecord).filter(AgreementOfSaleRecord.document_id == doc.id).first()
        if ag:
            agreement_res = {
                "id": ag.id,
                "document_id": ag.document_id,
                "certificate_number": ag.certificate_number,
                "certificate_issue_date": ag.certificate_issue_date,
                "account_reference": ag.account_reference,
                "unique_document_reference": ag.unique_document_reference,
                "purchased_by": ag.purchased_by,
                "description_of_document": ag.description_of_document,
                "description": ag.description,
                "consideration_price": ag.consideration_price,
                "seller_name": ag.seller_name,
                "buyer_name": ag.buyer_name,
                "stamp_duty_paid_by": ag.stamp_duty_paid_by,
                "stamp_duty_amount": ag.stamp_duty_amount,
                "agreement_type": ag.agreement_type,
                "agreement_date": ag.agreement_date,
                "overall_confidence": ag.overall_confidence,
                "is_verified": ag.is_verified,
                "matched_rtc_record_id": ag.matched_rtc_record_id,
                "matched_cadastral_parcel_id": ag.matched_cadastral_parcel_id,
                "matched_landowner_id": ag.matched_landowner_id,
                "match_notes": ag.match_notes,
            }

    # Build verification history payload
    history_res = [
        {
            "id": h.id,
            "verifier_id": h.verifier_id,
            "verifier_name": h.verifier.full_name if h.verifier else "Unknown",
            "verifier_employee_id": h.verifier.employee_id if h.verifier else None,
            "field_key": h.field_key,
            "previous_value": h.previous_value,
            "new_value": h.new_value,
            "action": h.action,
            "remarks": h.remarks,
            "created_at": h.created_at.isoformat(),
        }
        for h in history_db
    ]

    verified_at = get_verified_timestamp(db, doc)
    verifier_name, verifier_emp_id = get_verifier_identity(db, doc)

    return VerificationWorkspaceResponse(
        document_id=doc.id,
        original_filename=doc.original_filename,
        document_type=doc.document_type,
        mime_type=doc.mime_type,
        file_size=doc.file_size,
        uploaded_at=doc.uploaded_at,
        uploader_name=doc.uploaded_by.full_name if doc.uploaded_by else None,
        uploaded_by_employee_id=doc.uploaded_by.employee_id if doc.uploaded_by else None,
        claimed_at=doc.claimed_at,
        assigned_verifier_id=doc.assigned_verifier_id,
        assigned_verifier_name=doc.assigned_verifier.full_name if doc.assigned_verifier else None,
        assigned_verifier_employee_id=doc.assigned_verifier.employee_id if doc.assigned_verifier else None,
        verified_at=verified_at,
        verifier_name=verifier_name,
        verifier_employee_id=verifier_emp_id,
        processing_status=doc.processing_status.value if hasattr(doc.processing_status, "value") else str(doc.processing_status),
        verification_status=doc.verification_status.value if hasattr(doc.verification_status, "value") else str(doc.verification_status),
        page_count=page_count,
        fields=fields_res,
        landowners=landowners_res,
        crops=crops_res,
        cadastral_map=cadastral_res,
        agreement_of_sale=agreement_res,
        verification_history=history_res,
    )

@router.get("/documents/{document_id}/pages/{page_number}/image")
def get_document_page_image(
    document_id: str,
    page_number: int = 1,
    current_employee: Employee = Depends(require_verifier),
    db: Session = Depends(get_db),
):
    """Render and serve a specific document page as an image (for PDF and image viewers)."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc or not os.path.exists(doc.storage_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document file not found")

    if doc.mime_type == "application/pdf":
        try:
            pdf_doc = pymupdf.open(doc.storage_path)
            idx = max(0, min(page_number - 1, len(pdf_doc) - 1))
            page = pdf_doc[idx]
            pix = page.get_pixmap(dpi=150)
            img_bytes = pix.tobytes("png")
            pdf_doc.close()
            return Response(content=img_bytes, media_type="image/png")
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to render PDF page: {str(e)}")
    else:
        # Standard image (JPG / PNG)
        return FileResponse(
            path=doc.storage_path,
            media_type=doc.mime_type,
            filename=f"page_{page_number}_{doc.original_filename}",
        )

def _apply_cadastral_updates(db: Session, doc_id: str, payload: VerificationSaveRequest, mark_verified: bool = False) -> None:
    """Persist verifier edits to CadastralMap metadata and CadastralParcel rows."""
    cmap = db.query(CadastralMap).filter(CadastralMap.document_id == doc_id).first()
    if not cmap:
        return
    if payload.cadastral_metadata:
        for attr in ("district", "taluk", "hobli", "village", "scale_text"):
            if attr in payload.cadastral_metadata:
                setattr(cmap, attr, payload.cadastral_metadata[attr] or None)
        if "north_arrow_detected" in payload.cadastral_metadata:
            cmap.north_arrow_detected = bool(payload.cadastral_metadata["north_arrow_detected"])
    if payload.parcels is not None:
        existing_map = {p.id: p for p in cmap.parcels}
        for idx, p_in in enumerate(payload.parcels, 1):
            pid = p_in.get("id")
            if pid and pid in existing_map:
                parcel = existing_map[pid]
                parcel.survey_number = p_in.get("survey_number") or None
                parcel.hissa_number = p_in.get("hissa_number") or None
                parcel.area_text = p_in.get("area_text") or None
                parcel.area_acres = p_in.get("area_acres")
                parcel.area_guntas = p_in.get("area_guntas")
                parcel.validation_notes = p_in.get("validation_notes") or parcel.validation_notes
                if mark_verified:
                    parcel.is_verified = True
                    parcel.requires_human_review = False
            elif not pid and p_in.get("survey_number"):
                new_p = CadastralParcel(
                    cadastral_map_id=cmap.id,
                    parcel_index=len(cmap.parcels) + idx,
                    survey_number=p_in.get("survey_number"),
                    hissa_number=p_in.get("hissa_number") or None,
                    area_text=p_in.get("area_text") or None,
                    area_acres=p_in.get("area_acres"),
                    area_guntas=p_in.get("area_guntas"),
                    geometry_geojson=p_in.get("geometry_geojson"),
                    is_valid_geometry=bool(p_in.get("geometry_geojson")),
                    geometry_confidence=1.0 if p_in.get("geometry_geojson") else 0.0,
                    ocr_confidence=1.0,
                    validation_notes="Manually added/verified by verifier",
                    requires_human_review=not mark_verified,
                    is_verified=mark_verified,
                )
                db.add(new_p)
                cmap.parcel_count = (cmap.parcel_count or 0) + 1
    elif mark_verified:
        for parcel in cmap.parcels:
            parcel.is_verified = True
            parcel.requires_human_review = False


def _apply_agreement_updates(
    db: Session, doc_id: str, payload: VerificationSaveRequest, mark_verified: bool = False
) -> None:
    """Persist verifier edits to AgreementOfSaleRecord and refresh parcel/landowner associations."""
    ag = db.query(AgreementOfSaleRecord).filter(AgreementOfSaleRecord.document_id == doc_id).first()
    if not ag:
        return
    field_map = {f.field_key: f.corrected_value for f in payload.fields}
    for attr in AGREEMENT_MANDATORY_FIELD_KEYS:
        if attr in field_map:
            val = (field_map[attr] or "").strip() if field_map[attr] is not None else ""
            setattr(ag, attr, val or None)
    if mark_verified:
        ag.is_verified = True
    associate_agreement_with_land_records(db, ag)


@router.post("/documents/{document_id}/save-draft")
def save_verification_draft(
    document_id: str,
    payload: VerificationSaveRequest,
    request: Request,
    current_employee: Employee = Depends(require_verifier),
    db: Session = Depends(get_db),
):
    """Save in-progress verification draft. Document remains in UNDER_VERIFICATION."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    # Access conflict check
    if doc.assigned_verifier_id and doc.assigned_verifier_id != current_employee.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Document is claimed by another verifier")

    # Ensure document is claimed by current verifier
    doc.assigned_verifier_id = current_employee.id
    doc.processing_status = ProcessingStatus.UNDER_VERIFICATION
    doc.verification_status = VerificationStatus.UNDER_VERIFICATION

    client_ip = request.client.host if request.client else "unknown"

    # Update DocumentField corrections
    for f in payload.fields:
        field_row = db.query(DocumentField).filter(
            DocumentField.document_id == doc.id,
            DocumentField.field_key == f.field_key
        ).first()
        if field_row:
            old_val = field_row.corrected_value or field_row.normalized_value
            if f.not_on_document:
                field_row.corrected_value = None
                field_row.requires_human_review = False
                db.add(VerificationHistory(
                    document_id=doc.id,
                    verifier_id=current_employee.id,
                    field_key=f.field_key,
                    previous_value=old_val,
                    new_value=None,
                    action="NOT_ON_DOCUMENT",
                    remarks=payload.remarks or "Recorded as not on the document",
                ))
            else:
                field_row.corrected_value = f.corrected_value
                if f.is_confirmed:
                    field_row.requires_human_review = False
                if old_val != f.corrected_value:
                    history = VerificationHistory(
                        document_id=doc.id,
                        verifier_id=current_employee.id,
                        field_key=f.field_key,
                        previous_value=old_val,
                        new_value=f.corrected_value,
                        action="SAVE_DRAFT",
                        remarks=payload.remarks,
                    )
                    db.add(history)

    # Update child tables
    rtc = db.query(RTCRecord).filter(RTCRecord.document_id == doc.id).first()
    if rtc:
        if payload.landowners is not None:
            db.query(RTCLandowner).filter(RTCLandowner.rtc_record_id == rtc.id).delete()
            for lo in payload.landowners:
                db.add(RTCLandowner(
                    rtc_record_id=rtc.id,
                    owner_name=lo.owner_name,
                    extent_acres=lo.extent_acres,
                    extent_guntas=lo.extent_guntas,
                    sequence_no=lo.sequence_no,
                ))
        if payload.crops is not None:
            db.query(RTCCrop).filter(RTCCrop.rtc_record_id == rtc.id).delete()
            for cr in payload.crops:
                db.add(RTCCrop(
                    rtc_record_id=rtc.id,
                    crop_name=cr.crop_name,
                    cultivated_acres=cr.cultivated_acres,
                    cultivated_guntas=cr.cultivated_guntas,
                    season=cr.season,
                ))

    if doc.document_type == "CADASTRAL_MAP":
        _apply_cadastral_updates(db, doc.id, payload, mark_verified=False)
    elif doc.document_type == "AGREEMENT_OF_SALE":
        _apply_agreement_updates(db, doc.id, payload, mark_verified=False)

    db.commit()

    log_audit(
        db=db,
        action="VERIFICATION_DRAFT_SAVED",
        employee_id=current_employee.id,
        employee_code_attempted=current_employee.employee_id,
        ip_address=client_ip,
        details={"document_id": doc.id, "remarks": payload.remarks},
    )

    return {"status": "DRAFT_SAVED", "document_id": doc.id}

@router.post("/documents/{document_id}/submit")
def submit_verification(
    document_id: str,
    payload: VerificationSaveRequest,
    request: Request,
    current_employee: Employee = Depends(require_verifier),
    db: Session = Depends(get_db),
):
    """Submit final verification.
    STRICT RULE: All six field groups must be explicitly reviewed and confirmed.
    Never marks VERIFIED automatically.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    if doc.assigned_verifier_id and doc.assigned_verifier_id != current_employee.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Document is claimed by another verifier")

    client_ip = request.client.host if request.client else "unknown"

    # Enforce confirmation of all mandatory field groups (RTC, Cadastral Map, or Agreement of Sale)
    if doc.document_type == "CADASTRAL_MAP":
        required_keys = CADASTRAL_MANDATORY_FIELD_KEYS
    elif doc.document_type == "AGREEMENT_OF_SALE":
        required_keys = AGREEMENT_MANDATORY_FIELD_KEYS
    else:
        required_keys = MANDATORY_FIELD_KEYS
    confirmed_keys = {f.field_key for f in payload.fields if f.is_confirmed or f.not_on_document}
    missing_confirmations = required_keys - confirmed_keys
    if missing_confirmations:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": "UNREVIEWED_FIELDS_REMAINING",
                "message_en": f"All six field groups must be reviewed and confirmed before submission. Unreviewed: {list(missing_confirmations)}",
                "message_ka": f"ಸಲ್ಲಿಸುವ ಮೊದಲು ಎಲ್ಲಾ ಆರು ಕ್ಷೇತ್ರಗಳನ್ನು ಪರಿಶೀಲಿಸಿ ದೃಢೀಕರಿಸಬೇಕು. ಅಪೂರ್ಣ: {list(missing_confirmations)}",
                "unreviewed_fields": list(missing_confirmations),
            },
        )

    # 1. Update Document status to VERIFIED
    doc.assigned_verifier_id = current_employee.id
    doc.processing_status = ProcessingStatus.VERIFIED
    doc.verification_status = VerificationStatus.VERIFIED

    # 2. Update DocumentField values & record verification history
    for f in payload.fields:
        field_row = db.query(DocumentField).filter(
            DocumentField.document_id == doc.id,
            DocumentField.field_key == f.field_key
        ).first()
        if field_row:
            old_val = field_row.corrected_value or field_row.normalized_value
            if f.not_on_document:
                field_row.corrected_value = None
                field_row.requires_human_review = False
                history = VerificationHistory(
                    document_id=doc.id,
                    verifier_id=current_employee.id,
                    field_key=f.field_key,
                    previous_value=old_val,
                    new_value=None,
                    action="NOT_ON_DOCUMENT",
                    remarks=payload.remarks or "Recorded as not on the document",
                )
                db.add(history)
            else:
                new_val = f.corrected_value if f.corrected_value is not None else field_row.normalized_value
                field_row.corrected_value = new_val
                field_row.requires_human_review = False

                history = VerificationHistory(
                    document_id=doc.id,
                    verifier_id=current_employee.id,
                    field_key=f.field_key,
                    previous_value=old_val,
                    new_value=new_val,
                    action="VERIFY",
                    remarks=payload.remarks,
                )
                db.add(history)

    # 3. Update RTCRecord & child tables with verified values
    rtc = db.query(RTCRecord).filter(RTCRecord.document_id == doc.id).first()
    if rtc:
        if payload.landowners is not None:
            db.query(RTCLandowner).filter(RTCLandowner.rtc_record_id == rtc.id).delete()
            for lo in payload.landowners:
                db.add(RTCLandowner(
                    rtc_record_id=rtc.id,
                    owner_name=lo.owner_name,
                    extent_acres=lo.extent_acres,
                    extent_guntas=lo.extent_guntas,
                    sequence_no=lo.sequence_no,
                ))
        if payload.crops is not None:
            db.query(RTCCrop).filter(RTCCrop.rtc_record_id == rtc.id).delete()
            for cr in payload.crops:
                db.add(RTCCrop(
                    rtc_record_id=rtc.id,
                    crop_name=cr.crop_name,
                    cultivated_acres=cr.cultivated_acres,
                    cultivated_guntas=cr.cultivated_guntas,
                    season=cr.season,
                ))

    if doc.document_type == "CADASTRAL_MAP":
        _apply_cadastral_updates(db, doc.id, payload, mark_verified=True)
    elif doc.document_type == "AGREEMENT_OF_SALE":
        _apply_agreement_updates(db, doc.id, payload, mark_verified=True)

    db.commit()

    # 4. Audit log verification completion
    log_audit(
        db=db,
        action="VERIFICATION_COMPLETED",
        employee_id=current_employee.id,
        employee_code_attempted=current_employee.employee_id,
        ip_address=client_ip,
        details={"document_id": doc.id, "remarks": payload.remarks},
    )

    return {
        "status": "VERIFIED",
        "document_id": doc.id,
        "verification_status": "VERIFIED",
    }

@router.post("/documents/{document_id}/return")
def return_for_reprocessing(
    document_id: str,
    payload: VerificationReturnRequest,
    request: Request,
    current_employee: Employee = Depends(require_verifier),
    db: Session = Depends(get_db),
):
    """Return document for OCR reprocessing.
    Sets status back to OCR_PENDING, enqueues a new ProcessingJob, and requires mandatory remarks.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    if doc.assigned_verifier_id and doc.assigned_verifier_id != current_employee.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Document is claimed by another verifier")

    client_ip = request.client.host if request.client else "unknown"

    # Reset statuses
    doc.processing_status = ProcessingStatus.OCR_PENDING
    doc.verification_status = VerificationStatus.REPROCESS_REQUIRED
    doc.assigned_verifier_id = None
    doc.claimed_at = None

    # Enqueue new background job
    job = ProcessingJob(
        document_id=doc.id,
        status=JobStatus.PENDING,
        attempts=0,
    )
    db.add(job)

    # Record history
    history = VerificationHistory(
        document_id=doc.id,
        verifier_id=current_employee.id,
        field_key=None,
        previous_value=None,
        new_value=None,
        action="RETURN_REPROCESS",
        remarks=payload.remarks,
    )
    db.add(history)
    db.commit()
    wake_worker()

    log_audit(
        db=db,
        action="RETURNED_FOR_REPROCESSING",
        employee_id=current_employee.id,
        employee_code_attempted=current_employee.employee_id,
        ip_address=client_ip,
        details={"document_id": doc.id, "remarks": payload.remarks, "new_job_id": job.id},
    )

    return {
        "status": "RETURNED_FOR_REPROCESSING",
        "document_id": doc.id,
        "processing_status": "OCR_PENDING",
    }


@router.post("/documents/{document_id}/request-clearer-scan")
def request_clearer_scan(
    document_id: str,
    payload: VerificationClearerScanRequest,
    request: Request,
    current_employee: Employee = Depends(require_verifier),
    db: Session = Depends(get_db),
):
    """Send a document back to its uploader requesting a clearer scan (REUPLOAD_REQUIRED)."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    if doc.assigned_verifier_id and doc.assigned_verifier_id != current_employee.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Document is claimed by another verifier")

    client_ip = request.client.host if request.client else "unknown"

    doc.processing_status = ProcessingStatus.REUPLOAD_REQUIRED
    doc.verification_status = VerificationStatus.FAILED
    doc.assigned_verifier_id = None
    doc.claimed_at = None

    history = VerificationHistory(
        document_id=doc.id,
        verifier_id=current_employee.id,
        field_key=payload.reason[:100],
        previous_value=None,
        new_value=None,
        action="REQUEST_CLEARER_SCAN",
        remarks=payload.remarks,
    )
    db.add(history)
    db.commit()

    log_audit(
        db=db,
        action="CLEARER_SCAN_REQUESTED",
        employee_id=current_employee.id,
        employee_code_attempted=current_employee.employee_id,
        ip_address=client_ip,
        details={"document_id": doc.id, "reason": payload.reason, "remarks": payload.remarks},
    )

    return {
        "status": "REUPLOAD_REQUIRED",
        "document_id": doc.id,
        "processing_status": "REUPLOAD_REQUIRED",
    }
