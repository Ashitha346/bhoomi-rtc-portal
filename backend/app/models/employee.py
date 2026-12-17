import enum
from sqlalchemy import Column, String, DateTime, func, Enum
from sqlalchemy.orm import relationship
from backend.app.database import Base
from backend.app.models.base import GUID, generate_uuid

class EmployeeRole(str, enum.Enum):
    UPLOADER = "UPLOADER"
    VERIFIER = "VERIFIER"
    ADMIN = "ADMIN"

class EmployeeStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"

class Employee(Base):
    __tablename__ = "employees"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    employee_id = Column(String(50), unique=True, index=True, nullable=False)
    full_name = Column(String(255), nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(Enum(EmployeeRole, name="employee_role_enum", native_enum=False), nullable=False)
    status = Column(Enum(EmployeeStatus, name="employee_status_enum", native_enum=False), default=EmployeeStatus.ACTIVE, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    uploaded_documents = relationship("Document", foreign_keys="Document.uploaded_by_id", back_populates="uploaded_by")
    assigned_documents = relationship("Document", foreign_keys="Document.assigned_verifier_id", back_populates="assigned_verifier")
    verifications = relationship("VerificationHistory", back_populates="verifier")
    audit_logs = relationship("AuditLog", back_populates="employee")
