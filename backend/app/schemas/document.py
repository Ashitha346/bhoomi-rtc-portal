from datetime import datetime
from typing import List, Optional, Dict
from pydantic import BaseModel
from backend.app.models.document import ProcessingStatus, VerificationStatus


class DocumentTypeOption(BaseModel):
    id: str
    label_en: str
    label_ka: str


class DocumentConfigResponse(BaseModel):
    max_file_size_bytes: int
    allowed_extensions: List[str]
    min_image_width: int
    min_image_height: int
    timezone: str
    document_types: List[DocumentTypeOption]


class DocumentUploadResponse(BaseModel):
    id: str
    document_type: str
    original_filename: str
    file_size: int
    file_hash: str
    processing_status: ProcessingStatus
    verification_status: VerificationStatus
    lifecycle_status: Optional[str] = None
    badge_status: Optional[str] = None
    status_group: Optional[str] = None
    uploaded_at: datetime

    model_config = {"from_attributes": True}


class DocumentListItem(BaseModel):
    id: str
    document_type: str
    original_filename: str
    file_size: int
    processing_status: ProcessingStatus
    verification_status: VerificationStatus
    lifecycle_status: str
    badge_status: str
    status_group: str
    uploaded_at: datetime
    verified_at: Optional[datetime] = None
    failure_message_en: Optional[str] = None
    failure_message_ka: Optional[str] = None
    uploader_name: Optional[str] = None
    uploaded_by_employee_id: Optional[str] = None
    assigned_verifier_id: Optional[str] = None
    assigned_verifier_name: Optional[str] = None
    assigned_verifier_employee_id: Optional[str] = None
    verifier_name: Optional[str] = None
    verifier_employee_id: Optional[str] = None

    model_config = {"from_attributes": True}


class DocumentListResponse(BaseModel):
    total: int
    items: List[DocumentListItem]
    page: int
    page_size: int


class DocumentTimelineStep(BaseModel):
    key: str
    state: str
    timestamp: Optional[datetime] = None


class DocumentDetailResponse(BaseModel):
    id: str
    document_type: str
    original_filename: str
    file_size: int
    mime_type: str
    lifecycle_status: str
    badge_status: str
    status_group: str
    processing_status: ProcessingStatus
    verification_status: VerificationStatus
    uploaded_at: datetime
    verified_at: Optional[datetime] = None
    uploader_name: Optional[str] = None
    uploaded_by_employee_id: Optional[str] = None
    failure_message_en: Optional[str] = None
    failure_message_ka: Optional[str] = None
    timeline: List[DocumentTimelineStep]


class DailyUploadCount(BaseModel):
    date: str
    day: int
    label: str
    count: int
    is_today: bool


class UploaderAnalyticsResponse(BaseModel):
    total_uploaded: int
    uploaded_today: int
    uploaded_this_week: int
    uploaded_this_month: int
    successfully_processed: int
    currently_processing: int
    pending_ocr: int
    failed_uploads: int
    status_counts: Dict[str, int]
    group_counts: Dict[str, int]
    badge_counts: Dict[str, int]
    daily_uploads: List[DailyUploadCount]
    timezone: str


class VerifierAwaitingItem(BaseModel):
    id: str
    document_type: str
    original_filename: str
    uploaded_at: datetime
    uploader_name: Optional[str] = None
    uploaded_by_employee_id: Optional[str] = None
    fields_to_check: int = 0
    overall_confidence: Optional[float] = None
    claimed_by_me: bool = False


class VerifierAnalyticsResponse(BaseModel):
    total_assigned: int
    assigned_to_me: int
    pending_verification: int
    verified_documents: int
    verified: int
    documents_requiring_correction: int
    needs_correction: int
    processed_today: int
    average_verification_time_seconds: Optional[float] = None
    average_verification_time_formatted: Optional[str] = None
    verified_per_day: List[DailyUploadCount] = []
    status_breakdown: Dict[str, int] = {}
    awaiting_review: List[VerifierAwaitingItem] = []
    timezone: str = "Asia/Kolkata"


class VerifierHistoryItem(BaseModel):
    document_id: str
    document_type: str
    original_filename: str
    upload_date: datetime
    completed_date: Optional[datetime] = None
    verification_date: Optional[datetime] = None
    verification_status: str
    processing_status: str
    history_status: str
    uploader_name: Optional[str] = None
    uploader_employee_id: Optional[str] = None
    verifier_name: Optional[str] = None
    verifier_employee_id: Optional[str] = None


class VerifierHistoryResponse(BaseModel):
    total: int
    items: List[VerifierHistoryItem]
    page: int
    page_size: int
    uploader_options: List[str] = []
