import enum
from sqlalchemy import Column, String, BigInteger, DateTime, ForeignKey, Index, func, Enum
from sqlalchemy.orm import relationship
from backend.app.database import Base
from backend.app.models.base import GUID, generate_uuid

class ProcessingStatus(str, enum.Enum):
    UPLOADED = "UPLOADED"
    VALIDATING = "VALIDATING"
    OCR_PENDING = "OCR_PENDING"
    OCR_PROCESSING = "OCR_PROCESSING"
    EXTRACTION_COMPLETED = "EXTRACTION_COMPLETED"
    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    UNDER_VERIFICATION = "UNDER_VERIFICATION"
    VERIFIED = "VERIFIED"
    PROCESSING_FAILED = "PROCESSING_FAILED"
    REUPLOAD_REQUIRED = "REUPLOAD_REQUIRED"

class VerificationStatus(str, enum.Enum):
    NOT_STARTED = "NOT_STARTED"
    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    UNDER_VERIFICATION = "UNDER_VERIFICATION"
    VERIFIED = "VERIFIED"
    REPROCESS_REQUIRED = "REPROCESS_REQUIRED"
    FAILED = "FAILED"

class Document(Base):
    __tablename__ = "documents"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    document_type = Column(String(50), default="RTC", nullable=False)
    original_filename = Column(String(255), nullable=False)
    storage_path = Column(String(500), nullable=False)
    file_hash = Column(String(64), nullable=False)  # SHA-256
    mime_type = Column(String(100), nullable=False)
    file_size = Column(BigInteger, nullable=False)

    uploaded_by_id = Column(GUID(), ForeignKey("employees.id"), nullable=False, index=True)
    assigned_verifier_id = Column(GUID(), ForeignKey("employees.id"), nullable=True, index=True)
    claimed_at = Column(DateTime(timezone=True), nullable=True)

    processing_status = Column(
        Enum(ProcessingStatus, name="processing_status_enum", native_enum=False),
        default=ProcessingStatus.UPLOADED,
        nullable=False,
        index=True
    )
    verification_status = Column(
        Enum(VerificationStatus, name="verification_status_enum", native_enum=False),
        default=VerificationStatus.NOT_STARTED,
        nullable=False,
        index=True
    )

    uploaded_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    uploaded_by = relationship("Employee", foreign_keys=[uploaded_by_id], back_populates="uploaded_documents")
    assigned_verifier = relationship("Employee", foreign_keys=[assigned_verifier_id], back_populates="assigned_documents")
    jobs = relationship("ProcessingJob", back_populates="document", cascade="all, delete-orphan")
    ocr_results = relationship("OCRResult", back_populates="document", cascade="all, delete-orphan")
    rtc_record = relationship("RTCRecord", back_populates="document", uselist=False, cascade="all, delete-orphan")
    cadastral_map = relationship("CadastralMap", back_populates="document", uselist=False, cascade="all, delete-orphan")
    agreement_of_sale = relationship("AgreementOfSaleRecord", back_populates="document", uselist=False, cascade="all, delete-orphan")
    fields = relationship("DocumentField", back_populates="document", cascade="all, delete-orphan")
    verification_history = relationship("VerificationHistory", back_populates="document", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_documents_uploader_date", "uploaded_by_id", "uploaded_at"),
        Index("ix_documents_status_composite", "processing_status", "verification_status"),
        Index("ix_documents_uploader_type_date", "uploaded_by_id", "document_type", "uploaded_at"),
        Index("ix_documents_uploader_status_date", "uploaded_by_id", "processing_status", "uploaded_at"),
        Index("ix_documents_verifier_status", "assigned_verifier_id", "processing_status"),
    )
