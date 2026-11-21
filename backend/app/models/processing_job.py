import enum
from sqlalchemy import Column, String, Integer, Text, DateTime, ForeignKey, Index, func, Enum
from sqlalchemy.orm import relationship
from backend.app.database import Base
from backend.app.models.base import GUID, generate_uuid

class JobStatus(str, enum.Enum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"

class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    document_id = Column(GUID(), ForeignKey("documents.id"), nullable=False, index=True)
    status = Column(Enum(JobStatus, name="job_status_enum", native_enum=False), default=JobStatus.PENDING, nullable=False, index=True)
    attempts = Column(Integer, default=0, nullable=False)
    max_attempts = Column(Integer, default=3, nullable=False)
    error_message = Column(Text, nullable=True)

    scheduled_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    document = relationship("Document", back_populates="jobs")

    __table_args__ = (
        Index("ix_processing_jobs_queue", "status", "scheduled_at"),
    )
