from datetime import datetime
from pydantic import BaseModel, Field
from backend.app.models.employee import EmployeeRole, EmployeeStatus

class LoginRequest(BaseModel):
    employee_id: str = Field(..., description="Government issued Employee ID", min_length=2, max_length=50)
    password: str = Field(..., description="Account password", min_length=1)

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: EmployeeRole
    full_name: str
    employee_id: str

class EmployeeResponse(BaseModel):
    id: str
    employee_id: str
    full_name: str
    role: EmployeeRole
    status: EmployeeStatus
    created_at: datetime

    model_config = {"from_attributes": True}
