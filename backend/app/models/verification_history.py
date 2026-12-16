from sqlalchemy import Column, String, Text, DateTime, ForeignKey, Index, func
from sqlalchemy.orm import relationship
from backend.app.database import Base
from backend.app.models.base import GUID, generate_uuid

class VerificationHistory(Base):
    __tablename__ = "verification_history"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    document_id = Column(GUID(), ForeignKey("documents.id"), nullable=False, index=True)
    verifier_id = Column(GUID(), ForeignKey("employees.id"), nullable=False, index=True)
    field_key = Column(String(100), nullable=True)
    previous_value = Column(Text, nullable=True)
    new_value = Column(Text, nullable=True)
    action = Column(String(50), nullable=False)  # SAVE_DRAFT, VERIFY, RETURN_REPROCESS
    remarks = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    document = relationship("Document", back_populates="verification_history")
    verifier = relationship("Employee", back_populates="verifications")

    __table_args__ = (
        Index("ix_verif_hist_doc_date", "document_id", "created_at"),
        Index("ix_verif_hist_verifier_date", "verifier_id", "created_at"),
    )
