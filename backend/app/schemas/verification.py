from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator

class FieldVerificationInput(BaseModel):
    field_key: str
    corrected_value: Optional[str] = None
    is_confirmed: bool = False
    not_on_document: bool = False

class LandownerInput(BaseModel):
    owner_name: str
    extent_acres: Optional[float] = None
    extent_guntas: Optional[float] = None
    sequence_no: int = 1

class CropInput(BaseModel):
    crop_name: str
    cultivated_acres: Optional[float] = None
    cultivated_guntas: Optional[float] = None
    season: Optional[str] = None

class VerificationSaveRequest(BaseModel):
    fields: List[FieldVerificationInput]
    landowners: Optional[List[LandownerInput]] = None
    crops: Optional[List[CropInput]] = None
    cadastral_metadata: Optional[Dict[str, Any]] = None
    parcels: Optional[List[Dict[str, Any]]] = None
    remarks: Optional[str] = None

class VerificationReturnRequest(BaseModel):
    remarks: str = Field(..., min_length=3, description="Mandatory remarks explaining reason for reprocessing")


class VerificationClearerScanRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=100)
    remarks: str = Field(..., min_length=3, description="Mandatory remarks explaining why a clearer scan is requested")

    @field_validator("reason", "remarks")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Value must not be empty")
        return cleaned


class VerificationQueueItem(BaseModel):
    id: str
    document_type: str
    original_filename: str
    file_size: int
    uploaded_at: datetime
    claimed_at: Optional[datetime] = None
    assigned_verifier_id: Optional[str] = None
    assigned_verifier_name: Optional[str] = None
    assigned_verifier_employee_id: Optional[str] = None
    claimed_by_me: bool = False
    processing_status: str
    verification_status: str
    uploader_name: Optional[str] = None
    uploaded_by_employee_id: Optional[str] = None
    overall_confidence: Optional[float] = None
    needs_review_count: int = 0
    fields_to_check: int = 0

class VerificationQueueResponse(BaseModel):
    total: int
    items: List[VerificationQueueItem]
    page: int = 1
    page_size: int = 20
    uploader_options: List[str] = []

class DocumentFieldDetail(BaseModel):
    id: str
    field_key: str
    extracted_value: Optional[str] = None
    normalized_value: Optional[str] = None
    corrected_value: Optional[str] = None
    not_on_document: bool = False
    ocr_confidence: float = 0.0
    validation_confidence: float = 0.0
    requires_human_review: bool = False
    bbox: Optional[Any] = None
    page_number: int = 1

class VerificationWorkspaceResponse(BaseModel):
    document_id: str
    original_filename: str
    document_type: str
    mime_type: str
    file_size: int
    uploaded_at: datetime
    uploader_name: Optional[str] = None
    uploaded_by_employee_id: Optional[str] = None
    claimed_at: Optional[datetime] = None
    assigned_verifier_id: Optional[str] = None
    assigned_verifier_name: Optional[str] = None
    assigned_verifier_employee_id: Optional[str] = None
    verified_at: Optional[datetime] = None
    verifier_name: Optional[str] = None
    verifier_employee_id: Optional[str] = None
    processing_status: str
    verification_status: str
    page_count: int = 1
    fields: List[DocumentFieldDetail]
    landowners: List[Dict[str, Any]]
    crops: List[Dict[str, Any]]
    cadastral_map: Optional[Dict[str, Any]] = None
    agreement_of_sale: Optional[Dict[str, Any]] = None
    verification_history: List[Dict[str, Any]]
