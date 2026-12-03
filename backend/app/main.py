import os
from contextlib import asynccontextmanager

# Disable OneDNN/MKLDNN on Windows CPU before any Paddle imports occur
os.environ.setdefault("PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT", "False")

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from backend.app.routers import auth, protected_test, documents, analytics, verification, cadastral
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

# Allow CORS for frontend dev server (both localhost and 127.0.0.1)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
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

@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "module": "RTC Digitization Portal",
        "ocr_worker": get_worker_status(),
    }
