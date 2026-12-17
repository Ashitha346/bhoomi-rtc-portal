from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
import jwt

from backend.app.database import get_db
from backend.app.models.employee import Employee, EmployeeRole, EmployeeStatus
from backend.app.schemas.auth import LoginRequest, TokenResponse, EmployeeResponse
from backend.app.services.auth_service import verify_password, create_access_token, decode_access_token
from backend.app.services.audit_service import log_audit

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
security = HTTPBearer()

def get_current_employee(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
) -> Employee:
    """Validate bearer JWT token and return authenticated employee record."""
    token = credentials.credentials
    try:
        payload = decode_access_token(token)
        employee_id: str = payload.get("sub")
        if not employee_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token payload",
                headers={"WWW-Authenticate": "Bearer"},
            )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    employee = db.query(Employee).filter(Employee.employee_id == employee_id).first()
    if not employee:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Employee not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if employee.status != EmployeeStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Employee account is inactive or suspended",
        )
    return employee

def require_uploader(
    current_employee: Employee = Depends(get_current_employee)
) -> Employee:
    """Dependency: Restrict access strictly to UPLOADER role."""
    if current_employee.role != EmployeeRole.UPLOADER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: Uploader role required",
        )
    return current_employee

def require_verifier(
    current_employee: Employee = Depends(get_current_employee)
) -> Employee:
    """Dependency: Restrict access strictly to VERIFIER role."""
    if current_employee.role != EmployeeRole.VERIFIER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: Verifier role required",
        )
    return current_employee

def require_admin(
    current_employee: Employee = Depends(get_current_employee)
) -> Employee:
    """Dependency: Restrict access strictly to ADMIN role."""
    if current_employee.role != EmployeeRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: Admin role required",
        )
    return current_employee

@router.post("/login", response_model=TokenResponse)
def login(
    login_data: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Authenticate government employee using Employee ID and password."""
    client_ip = request.client.host if request.client else "unknown"
    emp_code = login_data.employee_id.strip()

    employee = db.query(Employee).filter(Employee.employee_id == emp_code).first()

    if not employee:
        log_audit(
            db=db,
            action="LOGIN_FAILED",
            employee_code_attempted=emp_code,
            ip_address=client_ip,
            details={"reason": "Nonexistent employee"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid employee ID or password",
        )

    if employee.status != EmployeeStatus.ACTIVE:
        log_audit(
            db=db,
            action="LOGIN_FAILED",
            employee_id=employee.id,
            employee_code_attempted=emp_code,
            ip_address=client_ip,
            details={"reason": "Account suspended or inactive"},
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Employee account is suspended or inactive",
        )

    if not verify_password(login_data.password, employee.password_hash):
        log_audit(
            db=db,
            action="LOGIN_FAILED",
            employee_id=employee.id,
            employee_code_attempted=emp_code,
            ip_address=client_ip,
            details={"reason": "Incorrect password"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid employee ID or password",
        )

    # Success: Create JWT Token
    token = create_access_token(
        data={
            "sub": employee.employee_id,
            "role": employee.role.value,
            "name": employee.full_name,
        }
    )

    log_audit(
        db=db,
        action="LOGIN_SUCCESS",
        employee_id=employee.id,
        employee_code_attempted=emp_code,
        ip_address=client_ip,
        details={"role": employee.role.value},
    )

    return TokenResponse(
        access_token=token,
        token_type="bearer",
        role=employee.role,
        full_name=employee.full_name,
        employee_id=employee.employee_id,
    )

@router.get("/me", response_model=EmployeeResponse)
def get_me(current_employee: Employee = Depends(get_current_employee)):
    """Retrieve profile and role information of the currently authenticated employee."""
    return current_employee
