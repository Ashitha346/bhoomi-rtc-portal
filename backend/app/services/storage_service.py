import os
import re
import uuid
import hashlib
from pathlib import Path
from datetime import datetime, timezone
from typing import Tuple
from backend.app.config import settings

def sanitize_filename(filename: str) -> str:
    """Strip path separators and dangerous characters from a filename."""
    # Remove directory separators and path traversal
    base = os.path.basename(filename)
    # Remove null bytes and non-printable characters
    clean = re.sub(r'[^a-zA-Z0-9_.-]', '_', base)
    return clean[:200] if clean else "document"

def compute_file_hash(content: bytes) -> str:
    """Calculate SHA-256 checksum of file contents."""
    return hashlib.sha256(content).hexdigest()

def get_storage_base_dir() -> Path:
    """Get the resolved storage directory path."""
    p = Path(settings.STORAGE_DIR).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p

def save_document_file(content: bytes, original_filename: str) -> Tuple[str, str, int]:
    """Save document content to persistent storage in a structured, non-public directory.
    Returns: (relative_or_absolute_storage_path, sha256_hash, file_size)
    """
    base_dir = get_storage_base_dir()
    now = datetime.now(timezone.utc)
    
    # Structure by Year/Month
    date_path = base_dir / "documents" / str(now.year) / f"{now.month:02d}"
    date_path.mkdir(parents=True, exist_ok=True)

    safe_name = sanitize_filename(original_filename)
    ext = os.path.splitext(safe_name)[1].lower()
    unique_name = f"{uuid.uuid4().hex}{ext}"
    
    target_path = date_path / unique_name
    
    with open(target_path, "wb") as f:
        f.write(content)
        
    file_hash = compute_file_hash(content)
    file_size = len(content)
    
    return str(target_path.resolve()), file_hash, file_size
