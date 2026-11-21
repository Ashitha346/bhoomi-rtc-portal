from sqlalchemy import Column, String, Text, Float, Boolean, Integer, DateTime, ForeignKey, Index, JSON, func
from sqlalchemy.orm import relationship
from backend.app.database import Base
from backend.app.models.base import GUID, generate_uuid

class DocumentField(Base):
    __tablename__ = "document_fields"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    document_id = Column(GUID(), ForeignKey("documents.id"), nullable=False, index=True)
    field_key = Column(String(100), nullable=False)
    extracted_value = Column(Text, nullable=True)
    normalized_value = Column(Text, nullable=True)
    corrected_value = Column(Text, nullable=True)
    ocr_confidence = Column(Float, nullable=True)
    validation_confidence = Column(Float, nullable=True)
    requires_human_review = Column(Boolean, default=False, nullable=False, index=True)
    bbox = Column(JSON, nullable=True)
    page_number = Column(Integer, default=1, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    document = relationship("Document", back_populates="fields")

    __table_args__ = (
        Index("ix_doc_fields_doc_key", "document_id", "field_key"),
    )
