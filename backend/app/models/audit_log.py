from sqlalchemy import Column, String, DateTime, ForeignKey, Index, JSON, func
from sqlalchemy.orm import relationship
from backend.app.database import Base
from backend.app.models.base import GUID, generate_uuid

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    employee_id = Column(GUID(), ForeignKey("employees.id"), nullable=True, index=True)
    employee_code_attempted = Column(String(50), nullable=True, index=True)
    action = Column(String(100), nullable=False, index=True)  # LOGIN_SUCCESS, LOGIN_FAILED, etc.
    ip_address = Column(String(100), nullable=True)
    details = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    employee = relationship("Employee", back_populates="audit_logs")

    __table_args__ = (
        Index("ix_audit_logs_action_date", "action", "created_at"),
    )
