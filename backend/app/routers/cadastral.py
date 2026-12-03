from typing import Optional
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session
from sqlalchemy import desc

from backend.app.database import get_db
from backend.app.models.employee import Employee, EmployeeRole
from backend.app.models.document import Document, ProcessingStatus
from backend.app.models.rtc_record import RTCRecord
from backend.app.models.cadastral_map import CadastralMap, RTCCadastralLink
from backend.app.routers.auth import get_current_employee
from backend.app.services.comparison_service import compare_rtc_and_cadastral_map
from backend.app.services.audit_service import log_audit

router = APIRouter(prefix="/api/v1/cadastral", tags=["Cadastral"])


class CompareRequest(BaseModel):
    rtc_document_id: str
    cadastral_document_id: str
    save_link: bool = True


def _serialize_cadastral_map(cmap: CadastralMap) -> dict:
    return {
        "id": cmap.id,
        "document_id": cmap.document_id,
        "district": cmap.district,
        "taluk": cmap.taluk,
        "hobli": cmap.hobli,
        "village": cmap.village,
        "scale_text": cmap.scale_text,
        "north_arrow_detected": cmap.north_arrow_detected,
        "north_orientation_deg": cmap.north_orientation_deg,
        "coordinate_system": cmap.coordinate_system,
        "image_width": cmap.image_width,
        "image_height": cmap.image_height,
        "page_number": cmap.page_number,
        "parcel_count": cmap.parcel_count,
        "overall_confidence": cmap.overall_confidence,
        "ocr_confidence": cmap.ocr_confidence,
        "geometry_confidence": cmap.geometry_confidence,
        "boundary_extraction_status": cmap.boundary_extraction_status,
        "geojson_feature_collection": cmap.geojson_feature_collection,
        "roads": cmap.roads or [],
        "water_bodies": cmap.water_bodies or [],
        "annotations": cmap.annotations or [],
        "warnings": cmap.warnings or [],
        "parcels": [
            {
                "id": p.id,
                "parcel_index": p.parcel_index,
                "survey_number": p.survey_number,
                "hissa_number": p.hissa_number,
                "label_text": p.label_text,
                "area_text": p.area_text,
                "area_acres": float(p.area_acres) if p.area_acres is not None else None,
                "area_guntas": float(p.area_guntas) if p.area_guntas is not None else None,
                "pixel_area": p.pixel_area,
                "perimeter_px": p.perimeter_px,
                "geometry_geojson": p.geometry_geojson,
                "geometry_wkt": p.geometry_wkt,
                "centroid": p.centroid,
                "bbox": p.bbox,
                "ocr_confidence": p.ocr_confidence,
                "geometry_confidence": p.geometry_confidence,
                "is_valid_geometry": p.is_valid_geometry,
                "validation_notes": p.validation_notes,
                "requires_human_review": p.requires_human_review,
                "is_verified": p.is_verified,
                "adjacent_features": p.adjacent_features or [],
            }
            for p in (cmap.parcels or [])
        ],
    }


@router.get("/documents/{document_id}")
def get_cadastral_map_details(
    document_id: str,
    current_employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
):
    """Return extracted cadastral map metadata, GeoJSON FeatureCollection, and parcel geometries."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    if current_employee.role == EmployeeRole.UPLOADER and doc.uploaded_by_id != current_employee.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this document")

    cmap = db.query(CadastralMap).filter(CadastralMap.document_id == doc.id).first()
    if not cmap:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cadastral map extraction not found for this document")

    return _serialize_cadastral_map(cmap)


@router.get("/documents/{cadastral_doc_id}/compare-rtc")
def list_and_compare_rtc_candidates(
    cadastral_doc_id: str,
    rtc_document_id: Optional[str] = Query(None),
    current_employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
):
    """List available processed RTC documents and optionally run comparison against the cadastral map."""
    cdoc = db.query(Document).filter(Document.id == cadastral_doc_id).first()
    if not cdoc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cadastral document not found")

    if current_employee.role == EmployeeRole.UPLOADER and cdoc.uploaded_by_id != current_employee.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    cmap = db.query(CadastralMap).filter(CadastralMap.document_id == cdoc.id).first()
    if not cmap:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cadastral map extraction not ready")

    rtc_query = (
        db.query(Document, RTCRecord)
        .join(RTCRecord, RTCRecord.document_id == Document.id)
        .filter(Document.document_type == "RTC")
        .order_by(desc(Document.uploaded_at))
    )
    if current_employee.role == EmployeeRole.UPLOADER:
        rtc_query = rtc_query.filter(Document.uploaded_by_id == current_employee.id)

    candidates = [
        {
            "document_id": d.id,
            "original_filename": d.original_filename,
            "processing_status": d.processing_status.value if hasattr(d.processing_status, "value") else str(d.processing_status),
            "survey_number": r.survey_number,
            "hissa_number": r.hissa_number,
            "village": r.village,
            "taluk": r.taluk,
            "total_acres": float(r.total_acres) if r.total_acres is not None else None,
            "total_guntas": float(r.total_guntas) if r.total_guntas is not None else None,
        }
        for d, r in rtc_query.limit(50).all()
    ]

    comparison = None
    if rtc_document_id:
        rdoc = db.query(Document).filter(Document.id == rtc_document_id).first()
        rrec = db.query(RTCRecord).filter(RTCRecord.document_id == rtc_document_id).first() if rdoc else None
        if not rdoc or not rrec:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selected RTC record not found")
        if current_employee.role == EmployeeRole.UPLOADER and rdoc.uploaded_by_id != current_employee.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to RTC document")
        comparison = compare_rtc_and_cadastral_map(rdoc, rrec, cdoc, cmap)

    return {
        "cadastral_document_id": cadastral_doc_id,
        "rtc_candidates": candidates,
        "comparison": comparison,
    }


@router.post("/compare")
def compare_rtc_and_map(
    payload: CompareRequest,
    request: Request,
    current_employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
):
    """Run jurisdiction-aware comparison between an RTC record and a Cadastral Map."""
    rdoc = db.query(Document).filter(Document.id == payload.rtc_document_id).first()
    cdoc = db.query(Document).filter(Document.id == payload.cadastral_document_id).first()
    if not rdoc or not cdoc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RTC or Cadastral document not found")

    if current_employee.role == EmployeeRole.UPLOADER and (
        rdoc.uploaded_by_id != current_employee.id or cdoc.uploaded_by_id != current_employee.id
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    rrec = db.query(RTCRecord).filter(RTCRecord.document_id == rdoc.id).first()
    cmap = db.query(CadastralMap).filter(CadastralMap.document_id == cdoc.id).first()
    if not rrec or not cmap:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Both RTC and Cadastral Map must complete extraction before comparison.",
        )

    result = compare_rtc_and_cadastral_map(rdoc, rrec, cdoc, cmap)

    if payload.save_link:
        link = RTCCadastralLink(
            rtc_document_id=rdoc.id,
            cadastral_document_id=cdoc.id,
            matched_parcel_id=result.get("matched_parcel_id"),
            match_status=result["match_status"],
            match_confidence=result["match_confidence"],
            comparison_summary=result,
            created_by_id=current_employee.id,
        )
        db.add(link)
        db.commit()

    client_ip = request.client.host if request.client else "unknown"
    log_audit(
        db=db,
        action="RTC_CADASTRAL_COMPARED",
        employee_id=current_employee.id,
        employee_code_attempted=current_employee.employee_id,
        ip_address=client_ip,
        details={
            "rtc_document_id": rdoc.id,
            "cadastral_document_id": cdoc.id,
            "match_status": result["match_status"],
            "match_confidence": result["match_confidence"],
            "matched_parcel_id": result.get("matched_parcel_id"),
        },
    )

    return result
