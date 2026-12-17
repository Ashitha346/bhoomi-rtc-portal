import os
from pathlib import Path
from pydantic_settings import BaseSettings

# Base directories
BASE_DIR = Path(__file__).resolve().parent.parent.parent
ENV_FILE = BASE_DIR / ".env"

class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/bhoomi_db"

    # JWT Authentication
    JWT_SECRET: str = "temporary-dev-secret-change-in-production-min-32-chars-long"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480  # 8 hours

    # PaddleOCR configuration
    PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT: bool = False

    # Local file storage
    STORAGE_DIR: str = str(BASE_DIR / "backend" / "storage")

    # File upload validation limits
    MAX_FILE_SIZE_BYTES: int = 15 * 1024 * 1024  # 15 MB
    MIN_IMAGE_WIDTH: int = 200
    MIN_IMAGE_HEIGHT: int = 200
    MAX_IMAGE_WIDTH: int = 10000
    MAX_IMAGE_HEIGHT: int = 10000

    # Display & Analytics Timezone
    APP_TIMEZONE: str = "Asia/Kolkata"

    # Centralized Multi-Laptop CORS configuration
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"
    CORS_ALLOW_LAN: bool = True

    model_config = {
        "env_file": str(ENV_FILE) if ENV_FILE.exists() else None,
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

settings = Settings()

# Ensure MKLDNN environment variable is propagated to process environment
os.environ["PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT"] = str(settings.PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT)
