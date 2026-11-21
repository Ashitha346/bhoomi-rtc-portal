from sqlalchemy import Column, Integer, Text, Float, String, DateTime, ForeignKey, Index, JSON, func
from sqlalchemy.orm import relationship
from backend.app.database import Base
from backend.app.models.base import GUID, generate_uuid

class OCRResult(Base):
    __tablename__ = "ocr_results"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    document_id = Column(GUID(), ForeignKey("documents.id"), nullable=False, index=True)
    page_number = Column(Integer, default=1, nullable=False)
    raw_text = Column(Text, nullable=False)
    bounding_boxes = Column(JSON, nullable=True)
    detected_language = Column(String(20), nullable=True)
    overall_confidence = Column(Float, nullable=True)
    ocr_engine = Column(String(50), default="PaddleOCR", nullable=False)
    processed_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    document = relationship("Document", back_populates="ocr_results")

    __table_args__ = (
        Index("ix_ocr_results_doc_page", "document_id", "page_number"),
    )
