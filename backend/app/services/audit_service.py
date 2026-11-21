from typing import Optional, Dict, Any
from sqlalchemy.orm import Session
from backend.app.models.audit_log import AuditLog

def log_audit(
    db: Session,
    action: str,
    employee_id: Optional[str] = None,
    employee_code_attempted: Optional[str] = None,
    ip_address: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> AuditLog:
    """Create and persist an audit log entry in the database."""
    log_entry = AuditLog(
        employee_id=employee_id,
        employee_code_attempted=employee_code_attempted,
        action=action,
        ip_address=ip_address,
        details=details,
    )
    db.add(log_entry)
    db.commit()
    db.refresh(log_entry)
    return log_entry
