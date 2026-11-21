from datetime import timedelta
import pytest
from backend.app.models.audit_log import AuditLog
from backend.app.services.auth_service import create_access_token

def test_login_success_uploader(client, db_session):
    response = client.post(
        "/api/v1/auth/login",
        json={"employee_id": "EMP_UP_TEST", "password": "TestPass123!"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["role"] == "UPLOADER"
    assert data["employee_id"] == "EMP_UP_TEST"
    assert data["full_name"] == "Uploader Test"

    # Check audit log
    audit = db_session.query(AuditLog).filter_by(action="LOGIN_SUCCESS", employee_code_attempted="EMP_UP_TEST").first()
    assert audit is not None
    assert audit.details.get("role") == "UPLOADER"

def test_login_success_verifier(client, db_session):
    response = client.post(
        "/api/v1/auth/login",
        json={"employee_id": "EMP_VR_TEST", "password": "TestPass456!"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["role"] == "VERIFIER"
    assert data["employee_id"] == "EMP_VR_TEST"

    # Check audit log
    audit = db_session.query(AuditLog).filter_by(action="LOGIN_SUCCESS", employee_code_attempted="EMP_VR_TEST").first()
    assert audit is not None
    assert audit.details.get("role") == "VERIFIER"

def test_login_wrong_password(client, db_session):
    response = client.post(
        "/api/v1/auth/login",
        json={"employee_id": "EMP_UP_TEST", "password": "WrongPassword999!"},
    )
    assert response.status_code == 401
    assert "Invalid employee ID or password" in response.json()["detail"]

    # Check audit log
    audit = db_session.query(AuditLog).filter_by(action="LOGIN_FAILED", employee_code_attempted="EMP_UP_TEST").order_by(AuditLog.created_at.desc()).first()
    assert audit is not None
    assert audit.details.get("reason") == "Incorrect password"

def test_login_nonexistent_employee(client, db_session):
    response = client.post(
        "/api/v1/auth/login",
        json={"employee_id": "NON_EXISTENT_999", "password": "SomePassword123!"},
    )
    assert response.status_code == 401
    assert "Invalid employee ID or password" in response.json()["detail"]

    # Check audit log
    audit = db_session.query(AuditLog).filter_by(action="LOGIN_FAILED", employee_code_attempted="NON_EXISTENT_999").first()
    assert audit is not None
    assert audit.details.get("reason") == "Nonexistent employee"

def test_login_suspended_employee(client, db_session):
    response = client.post(
        "/api/v1/auth/login",
        json={"employee_id": "EMP_SUSPENDED", "password": "TestPass789!"},
    )
    assert response.status_code == 403
    assert "suspended" in response.json()["detail"]

def test_invalid_token(client):
    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer this-is-an-invalid-garbage-token"},
    )
    assert response.status_code == 401
    assert "Could not validate credentials" in response.json()["detail"]

def test_expired_token(client):
    # Create an expired token (1 minute in the past)
    expired_token = create_access_token(
        data={"sub": "EMP_UP_TEST", "role": "UPLOADER", "name": "Uploader Test"},
        expires_delta=timedelta(minutes=-1),
    )
    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert response.status_code == 401
    assert "Token has expired" in response.json()["detail"]

def test_uploader_access_uploader_endpoint(client):
    # Login as uploader
    login_res = client.post(
        "/api/v1/auth/login",
        json={"employee_id": "EMP_UP_TEST", "password": "TestPass123!"},
    )
    token = login_res.json()["access_token"]

    # Hit uploader-only endpoint
    response = client.get(
        "/api/v1/test/uploader-only",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["role"] == "UPLOADER"
    assert response.json()["access"] == "granted"

def test_uploader_hitting_verifier_endpoint_forbidden(client):
    # Login as uploader
    login_res = client.post(
        "/api/v1/auth/login",
        json={"employee_id": "EMP_UP_TEST", "password": "TestPass123!"},
    )
    token = login_res.json()["access_token"]

    # Hit verifier-only endpoint
    response = client.get(
        "/api/v1/test/verifier-only",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403
    assert "Verifier role required" in response.json()["detail"]

def test_verifier_access_verifier_endpoint(client):
    # Login as verifier
    login_res = client.post(
        "/api/v1/auth/login",
        json={"employee_id": "EMP_VR_TEST", "password": "TestPass456!"},
    )
    token = login_res.json()["access_token"]

    # Hit verifier-only endpoint
    response = client.get(
        "/api/v1/test/verifier-only",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["role"] == "VERIFIER"
    assert response.json()["access"] == "granted"

def test_verifier_hitting_uploader_endpoint_forbidden(client):
    # Login as verifier
    login_res = client.post(
        "/api/v1/auth/login",
        json={"employee_id": "EMP_VR_TEST", "password": "TestPass456!"},
    )
    token = login_res.json()["access_token"]

    # Hit uploader-only endpoint
    response = client.get(
        "/api/v1/test/uploader-only",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403
    assert "Uploader role required" in response.json()["detail"]

def test_get_me_success(client):
    login_res = client.post(
        "/api/v1/auth/login",
        json={"employee_id": "EMP_UP_TEST", "password": "TestPass123!"},
    )
    token = login_res.json()["access_token"]

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["employee_id"] == "EMP_UP_TEST"
    assert data["full_name"] == "Uploader Test"
    assert data["role"] == "UPLOADER"
    assert data["status"] == "ACTIVE"
