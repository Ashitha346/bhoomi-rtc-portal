import io
import os
from typing import Tuple, Dict
from PIL import Image
import pymupdf
from backend.app.config import settings

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".pdf"}

# Bilingual error descriptions
ERROR_MESSAGES = {
    "EMPTY_FILE": {
        "en": "The uploaded file is empty (0 bytes). Please upload a valid document.",
        "ka": "ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ಫೈಲ್ ಖಾಲಿಯಾಗಿದೆ (0 ಬೈಟ್‌ಗಳು). ದಯವಿಟ್ಟು ಮಾನ್ಯವಾದ ದಾಖಲೆಯನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.",
    },
    "FILE_TOO_LARGE": {
        "en": f"File size exceeds the permitted limit of {settings.MAX_FILE_SIZE_BYTES // (1024*1024)} MB.",
        "ka": f"ಫೈಲ್ ಗಾತ್ರವು ಅನುಮತಿಸಲಾದ {settings.MAX_FILE_SIZE_BYTES // (1024*1024)} MB ಮಿತಿಯನ್ನು ಮೀರಿದೆ.",
    },
    "UNSUPPORTED_EXTENSION": {
        "en": "Unsupported file extension. Only JPG, JPEG, PNG, and PDF files are allowed.",
        "ka": "ಬೆಂಬಲಿಸದ ಫೈಲ್ ವಿಸ್ತರಣೆ. JPG, JPEG, PNG ಮತ್ತು PDF ಫೈಲ್‌ಗಳನ್ನು ಮಾತ್ರ ಅನುಮತಿಸಲಾಗಿದೆ.",
    },
    "MIME_MISMATCH": {
        "en": "File content does not match its extension. Executables, scripts, or disguised files are strictly prohibited.",
        "ka": "ಫೈಲ್ ವಿಷಯವು ಅದರ ವಿಸ್ತರಣೆಗೆ ಹೊಂದಿಕೆಯಾಗುತ್ತಿಲ್ಲ. ಸ್ಕ್ರಿಪ್ಟ್‌ಗಳು ಅಥವಾ ಇತರ ನಕಲಿ ಫೈಲ್‌ಗಳನ್ನು ಕಟ್ಟುನಿಟ್ಟಾಗಿ ನಿಷೇಧಿಸಲಾಗಿದೆ.",
    },
    "CORRUPTED_IMAGE": {
        "en": "The image file is corrupted, truncated, or unreadable. Please check the file and try again.",
        "ka": "ಚಿತ್ರದ ಫೈಲ್ ಹಾಳಾಗಿದೆ ಅಥವಾ ಓದಲು ಸಾಧ್ಯವಾಗುತ್ತಿಲ್ಲ. ದಯವಿಟ್ಟು ಫೈಲ್ ಪರಿಶೀಲಿಸಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.",
    },
    "INVALID_IMAGE_DIMENSIONS": {
        "en": f"Image dimensions are invalid. Minimum resolution is {settings.MIN_IMAGE_WIDTH}x{settings.MIN_IMAGE_HEIGHT}px.",
        "ka": f"ಚಿತ್ರದ ಆಯಾಮಗಳು ಅಮಾನ್ಯವಾಗಿವೆ. ಕನಿಷ್ಠ ರೆಸಲ್ಯೂಶನ್ {settings.MIN_IMAGE_WIDTH}x{settings.MIN_IMAGE_HEIGHT}px ಆಗಿರಬೇಕು.",
    },
    "CORRUPTED_PDF": {
        "en": "The PDF file is corrupted, encrypted, or contains zero readable pages.",
        "ka": "PDF ಫೈಲ್ ಹಾಳಾಗಿದೆ, ಪಾಸ್‌ವರ್ಡ್ ರಕ್ಷಿತವಾಗಿದೆ ಅಥವಾ ಯಾವುದೇ ಓದಲು ಯೋಗ್ಯ ಪುಟಗಳನ್ನು ಹೊಂದಿಲ್ಲ.",
    },
}

class ValidationError(Exception):
    def __init__(self, error_code: str, details: str = ""):
        self.error_code = error_code
        self.message_en = ERROR_MESSAGES.get(error_code, {}).get("en", "Invalid file.")
        self.message_ka = ERROR_MESSAGES.get(error_code, {}).get("ka", "ಅಮಾನ್ಯ ಫೈಲ್.")
        self.details = details
        super().__init__(self.message_en)

    def to_dict(self) -> Dict[str, str]:
        return {
            "error_code": self.error_code,
            "message_en": self.message_en,
            "message_ka": self.message_ka,
            "details": self.details,
        }

def detect_mime_from_bytes(content: bytes) -> str:
    """Inspect magic byte signatures to detect the actual MIME type."""
    if len(content) < 4:
        return "application/octet-stream"
        
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"MZ"):
        return "application/x-dosexec"
    if content.startswith(b"PK\x03\x04"):
        return "application/zip"
    if content.startswith(b"GIF87a") or content.startswith(b"GIF89a"):
        return "image/gif"
    
    return "application/octet-stream"

def validate_document_file(content: bytes, original_filename: str) -> Tuple[str, str]:
    """Validate file extension, size, real magic-byte MIME type, and internal integrity.
    Returns: (detected_mime_type, file_extension)
    Raises: ValidationError with bilingual error descriptions.
    """
    file_size = len(content)
    if file_size == 0:
        raise ValidationError("EMPTY_FILE")

    if file_size > settings.MAX_FILE_SIZE_BYTES:
        raise ValidationError(
            "FILE_TOO_LARGE",
            f"Uploaded size: {file_size} bytes, Max allowed: {settings.MAX_FILE_SIZE_BYTES} bytes"
        )

    _, ext = os.path.splitext(original_filename.lower())
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError("UNSUPPORTED_EXTENSION", f"Received extension: '{ext}'")

    real_mime = detect_mime_from_bytes(content)

    # Cross-check extension against actual MIME
    if ext == ".pdf":
        if real_mime != "application/pdf":
            raise ValidationError("MIME_MISMATCH", f"Expected PDF but detected {real_mime}")
        # Verify PDF integrity with PyMuPDF
        try:
            doc = pymupdf.open(stream=content, filetype="pdf")
            if doc.page_count == 0:
                raise ValidationError("CORRUPTED_PDF", "PDF contains 0 pages")
            # Probe first page
            page = doc[0]
            rect = page.rect
            if rect.width <= 0 or rect.height <= 0:
                raise ValidationError("CORRUPTED_PDF", "PDF page dimensions invalid")
            doc.close()
        except ValidationError:
            raise
        except Exception as e:
            raise ValidationError("CORRUPTED_PDF", str(e))

    elif ext in {".jpg", ".jpeg", ".png"}:
        expected_mime = "image/png" if ext == ".png" else "image/jpeg"
        if real_mime != expected_mime:
            raise ValidationError("MIME_MISMATCH", f"Expected {expected_mime} but detected {real_mime}")

        # Verify image integrity and dimensions with Pillow
        try:
            with Image.open(io.BytesIO(content)) as img:
                img.verify()
            
            # Reopen to inspect dimensions (verify() closes/invalidates the image object)
            with Image.open(io.BytesIO(content)) as img:
                width, height = img.size
                if width < settings.MIN_IMAGE_WIDTH or height < settings.MIN_IMAGE_HEIGHT:
                    raise ValidationError(
                        "INVALID_IMAGE_DIMENSIONS",
                        f"Image dimensions {width}x{height}px are below minimum {settings.MIN_IMAGE_WIDTH}x{settings.MIN_IMAGE_HEIGHT}px"
                    )
                if width > settings.MAX_IMAGE_WIDTH or height > settings.MAX_IMAGE_HEIGHT:
                    raise ValidationError(
                        "INVALID_IMAGE_DIMENSIONS",
                        f"Image dimensions {width}x{height}px exceed maximum {settings.MAX_IMAGE_WIDTH}x{settings.MAX_IMAGE_HEIGHT}px"
                    )
        except ValidationError:
            raise
        except Exception as e:
            raise ValidationError("CORRUPTED_IMAGE", str(e))

    return real_mime, ext
