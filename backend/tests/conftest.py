import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.employee import Employee, EmployeeRole, EmployeeStatus
from backend.app.models.audit_log import AuditLog
from backend.app.services.auth_service import hash_password

# Use StaticPool so all connections share the same in-memory SQLite database
engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Pre-compute test hashes once to keep test execution fast
HASH_UPLOADER = hash_password("TestPass123!")
HASH_VERIFIER = hash_password("TestPass456!")
HASH_SUSPENDED = hash_password("TestPass789!")

@pytest.fixture(autouse=True)
def setup_database():
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    
    uploader = Employee(
        employee_id="EMP_UP_TEST",
        full_name="Uploader Test",
        role=EmployeeRole.UPLOADER,
        password_hash=HASH_UPLOADER,
        status=EmployeeStatus.ACTIVE,
    )
    uploader2 = Employee(
        employee_id="EMP_UP_TEST2",
        full_name="Uploader Two",
        role=EmployeeRole.UPLOADER,
        password_hash=HASH_UPLOADER,
        status=EmployeeStatus.ACTIVE,
    )
    verifier = Employee(
        employee_id="EMP_VR_TEST",
        full_name="Verifier Test",
        role=EmployeeRole.VERIFIER,
        password_hash=HASH_VERIFIER,
        status=EmployeeStatus.ACTIVE,
    )
    verifier2 = Employee(
        employee_id="EMP_VR_TEST2",
        full_name="Verifier Two",
        role=EmployeeRole.VERIFIER,
        password_hash=HASH_VERIFIER,
        status=EmployeeStatus.ACTIVE,
    )
    suspended = Employee(
        employee_id="EMP_SUSPENDED",
        full_name="Suspended Test",
        role=EmployeeRole.UPLOADER,
        password_hash=HASH_SUSPENDED,
        status=EmployeeStatus.SUSPENDED,
    )
    session.add_all([uploader, uploader2, verifier, verifier2, suspended])
    session.commit()
    session.close()

    yield

    Base.metadata.drop_all(bind=engine)

@pytest.fixture
def db_session():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()

@pytest.fixture
def client():
    def override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
