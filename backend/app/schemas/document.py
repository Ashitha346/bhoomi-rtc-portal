from datetime import datetime
from typing import List, Optional, Dict
from pydantic import BaseModel
from backend.app.models.document import ProcessingStatus, VerificationStatus

class DocumentUploadResponse(BaseModel):
    id: str
    document_type: str
    original_filename: str
    file_size: int
    file_hash: str
    processing_status: ProcessingStatus
    verification_status: VerificationStatus
    uploaded_at: datetime

    model_config = {"from_attributes": True}

class DocumentListItem(BaseModel):
    id: str
    document_type: str
    original_filename: str
    file_size: int
    processing_status: ProcessingStatus
    verification_status: VerificationStatus
    uploaded_at: datetime
    uploader_name: Optional[str] = None
    assigned_verifier_id: Optional[str] = None

    model_config = {"from_attributes": True}

class DocumentListResponse(BaseModel):
    total: int
    items: List[DocumentListItem]
    page: int
    page_size: int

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

class VerifierAnalyticsResponse(BaseModel):
    total_assigned: int
    pending_verification: int
    verified_documents: int
    documents_requiring_correction: int
    processed_today: int
    average_verification_time_seconds: Optional[float] = None
    average_verification_time_formatted: Optional[str] = None

class VerifierHistoryItem(BaseModel):
    document_id: str
    original_filename: str
    upload_date: datetime
    verification_date: Optional[datetime] = None
    verification_status: str
    processing_status: str
    assigned_verifier_id: Optional[str] = None
    assigned_verifier_name: Optional[str] = None
    uploader_name: Optional[str] = None

class VerifierHistoryResponse(BaseModel):
    total: int
    items: List[VerifierHistoryItem]
    page: int
    page_size: int
