from datetime import datetime
from typing import Dict, List, Optional
from pydantic import BaseModel


class AdminEmployeeOption(BaseModel):
    id: str
    employee_id: str
    full_name: str
    role: str
    status: str


class AdminUploaderActivity(BaseModel):
    id: str
    employee_id: str
    full_name: str
    status: str
    total_uploaded: int = 0
    verified_count: int = 0
    pending_count: int = 0
    rejected_count: int = 0
    last_upload_at: Optional[datetime] = None


class AdminVerifierActivity(BaseModel):
    id: str
    employee_id: str
    full_name: str
    status: str
    currently_assigned: int = 0
    verified_count: int = 0
    sent_back_count: int = 0
    last_activity_at: Optional[datetime] = None


class AdminOverviewResponse(BaseModel):
    total_uploaded: int
    total_processed: int
    total_verified: int
    total_pending_verification: int
    total_rejected: int
    total_processing: int
    document_type_counts: Dict[str, int]
    status_counts: Dict[str, int]
    uploader_activity: List[AdminUploaderActivity]
    verifier_activity: List[AdminVerifierActivity]
    uploaders: List[AdminEmployeeOption]
    verifiers: List[AdminEmployeeOption]
    timezone: str


class AdminDocumentItem(BaseModel):
    id: str
    document_type: str
    original_filename: str
    file_size: int
    processing_status: str
    verification_status: str
    admin_status: str
    uploaded_by_id: str
    uploader_name: str
    uploader_employee_id: str
    uploaded_at: datetime
    assigned_verifier_id: Optional[str] = None
    assigned_verifier_name: Optional[str] = None
    assigned_verifier_employee_id: Optional[str] = None
    verifier_name: Optional[str] = None
    verifier_employee_id: Optional[str] = None
    verified_at: Optional[datetime] = None
    failure_reason: Optional[str] = None


class AdminDocumentListResponse(BaseModel):
    total: int
    items: List[AdminDocumentItem]
    page: int
    page_size: int


class AdminDocumentFieldItem(BaseModel):
    id: str
    field_key: str
    extracted_value: Optional[str] = None
    normalized_value: Optional[str] = None
    corrected_value: Optional[str] = None
    ocr_confidence: float
    validation_confidence: float
    requires_human_review: bool
    page_number: int


class AdminVerificationHistoryEntry(BaseModel):
    id: str
    verifier_id: str
    verifier_name: str
    verifier_employee_id: Optional[str] = None
    field_key: Optional[str] = None
    previous_value: Optional[str] = None
    new_value: Optional[str] = None
    action: str
    remarks: Optional[str] = None
    created_at: datetime


class AdminDocumentDetailResponse(BaseModel):
    id: str
    document_type: str
    original_filename: str
    mime_type: str
    file_size: int
    processing_status: str
    verification_status: str
    admin_status: str
    uploader_name: str
    uploader_employee_id: str
    uploaded_at: datetime
    assigned_verifier_name: Optional[str] = None
    assigned_verifier_employee_id: Optional[str] = None
    claimed_at: Optional[datetime] = None
    verifier_name: Optional[str] = None
    verifier_employee_id: Optional[str] = None
    verified_at: Optional[datetime] = None
    failure_reason: Optional[str] = None
    fields: List[AdminDocumentFieldItem]
    verification_history: List[AdminVerificationHistoryEntry]
