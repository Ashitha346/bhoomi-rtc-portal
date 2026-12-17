import os
from contextlib import asynccontextmanager

# Disable OneDNN/MKLDNN on Windows CPU before any Paddle imports occur
os.environ.setdefault("PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT", "False")

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from backend.app.config import settings
from backend.app.routers import auth, protected_test, documents, analytics, verification, cadastral, admin
from backend.app.worker import (
    start_background_worker,
    stop_background_worker,
    get_worker_status,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage embedded OCR background worker startup and graceful shutdown."""
    is_test_env = bool(os.environ.get("PYTEST_CURRENT_TEST")) or (
        os.environ.get("BHOOMI_DISABLE_EMBEDDED_WORKER") == "1"
    )
    if not is_test_env:
        start_background_worker(poll_interval=1.5)
    try:
        yield
    finally:
        if not is_test_env:
            stop_background_worker(timeout=5.0)


app = FastAPI(
    title="Bhoomi RTC Land Record Digitization Portal",
    version="1.0.0",
    description="Government Administration Portal - RTC Digitization Module",
    lifespan=lifespan,
)

# Allow CORS for frontend dev server and configured multi-laptop origins
_allowed_origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
_lan_origin_regex = (
    r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3}|\[::1\])(:\d+)?$"
    if settings.CORS_ALLOW_LAN
    else None
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_origin_regex=_lan_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(SQLAlchemyError)
async def sqlalchemy_exception_handler(request: Request, exc: SQLAlchemyError):
    """Return a structured JSON error inside CORSMiddleware when the database is unavailable or fails."""
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Database connection error. Please ensure PostgreSQL is running."},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Ensure unexpected server errors stay inside CORSMiddleware so CORS headers are preserved."""
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error."},
    )

# Include routers
app.include_router(auth.router)
app.include_router(protected_test.router)
app.include_router(documents.router)
app.include_router(analytics.router)
app.include_router(verification.router)
app.include_router(cadastral.router)
app.include_router(admin.router)

@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "module": "RTC Digitization Portal",
        "ocr_worker": get_worker_status(),
    }
