from fastapi import APIRouter, Depends
from backend.app.models.employee import Employee
from backend.app.routers.auth import require_uploader, require_verifier

router = APIRouter(prefix="/api/v1/test", tags=["Protected Tests"])

@router.get("/uploader-only")
def uploader_only_route(employee: Employee = Depends(require_uploader)):
    """Restricted strictly to employees with UPLOADER role."""
    return {
        "message": f"Welcome Uploader {employee.full_name}",
        "role": employee.role,
        "access": "granted",
    }

@router.get("/verifier-only")
def verifier_only_route(employee: Employee = Depends(require_verifier)):
    """Restricted strictly to employees with VERIFIER role."""
    return {
        "message": f"Welcome Verifier {employee.full_name}",
        "role": employee.role,
        "access": "granted",
    }
