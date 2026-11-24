import os
from typing import List, Tuple, Dict, Any
import cv2
import numpy as np
from PIL import Image
import pymupdf

def load_document_pages(file_path: str) -> List[Tuple[int, np.ndarray]]:
    """Load pages from an image or PDF file.
    Returns a list of (page_number, bgr_image_array), 1-indexed.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Document file not found at: {file_path}")

    _, ext = os.path.splitext(file_path.lower())
    
    if ext == ".pdf":
        return _render_pdf_pages(file_path)
    else:
        return _load_single_image(file_path)

def _render_pdf_pages(file_path: str, dpi: int = 300) -> List[Tuple[int, np.ndarray]]:
    """Render each page of a PDF document at 300 DPI into high-resolution BGR images."""
    pages = []
    doc = pymupdf.open(file_path)
    try:
        for idx in range(len(doc)):
            page = doc[idx]
            pix = page.get_pixmap(dpi=dpi)
            # PyMuPDF pix.samples format is RGB (or RGBA)
            if pix.alpha:
                img_rgba = np.frombuffer(pix.samples, dtype=np.uint8).reshape((pix.height, pix.width, 4))
                img_bgr = cv2.cvtColor(img_rgba, cv2.COLOR_RGBA2BGR)
            else:
                img_rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape((pix.height, pix.width, 3))
                img_bgr = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR)
            pages.append((idx + 1, img_bgr))
    finally:
        doc.close()
    return pages

def _load_single_image(file_path: str) -> List[Tuple[int, np.ndarray]]:
    """Safely load an image on Windows supporting Unicode paths."""
    # Use Pillow to read bytes then convert to OpenCV BGR to avoid Windows path issues
    with Image.open(file_path) as pil_img:
        img_rgb = pil_img.convert("RGB")
        img_np = np.array(img_rgb)
        img_bgr = cv2.cvtColor(img_np, cv2.COLOR_RGB2BGR)
    return [(1, img_bgr)]

def deskew_image(image: np.ndarray) -> Tuple[np.ndarray, float]:
    """Calculate skew angle of text lines and rotate to straighten."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    # Threshold inverted so text is foreground
    thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) < 50:
        return image, 0.0

    angle = cv2.minAreaRect(coords)[-1]
    # minAreaRect returns angle in [-90, 0)
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle

    # Only deskew if angle is significant but not 90-degree rotated
    if abs(angle) > 0.5 and abs(angle) < 25.0:
        (h, w) = image.shape[:2]
        center = (w // 2, h // 2)
        M = cv2.getRotationMatrix2D(center, angle, 1.0)
        rotated = cv2.warpAffine(
            image, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255)
        )
        return rotated, angle
    return image, 0.0

def enhance_contrast(image: np.ndarray) -> np.ndarray:
    """Apply CLAHE on the Lightness channel in LAB space for local contrast enhancement."""
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    cl = clahe.apply(l)
    limg = cv2.merge((cl, a, b))
    return cv2.cvtColor(limg, cv2.COLOR_LAB2BGR)

def check_readability(image: np.ndarray) -> Dict[str, Any]:
    """Perform document readability check using Laplacian blur variance and brightness."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    mean_brightness = float(np.mean(gray))
    std_brightness = float(np.std(gray))

    # Laplacian variance below 30 is typically severely blurred
    is_sharp = laplacian_var >= 30.0
    # Contrast is sufficient if standard deviation >= 20
    has_contrast = std_brightness >= 20.0
    is_readable = is_sharp and has_contrast

    return {
        "sharpness_score": round(laplacian_var, 2),
        "mean_brightness": round(mean_brightness, 2),
        "contrast_score": round(std_brightness, 2),
        "is_readable": is_readable,
    }

def preprocess_image(image: np.ndarray) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Complete OpenCV preprocessing pipeline per specification:
    1. Readability check (sharpness & contrast)
    2. Resizing (scale up if resolution is low for OCR)
    3. Noise reduction (bilateral filter)
    4. Contrast enhancement (CLAHE)
    5. Deskew correction
    """
    metrics = check_readability(image)

    # 1. Resize: normalize resolution so max dimension is ~1400 for fast, accurate OCR
    h, w = image.shape[:2]
    processed = image
    if max(h, w) > 1400:
        scale = 1400.0 / max(h, w)
        new_w = int(w * scale)
        new_h = int(h * scale)
        processed = cv2.resize(processed, (new_w, new_h), interpolation=cv2.INTER_AREA)
    elif max(h, w) < 800:
        scale = 800.0 / max(h, w)
        new_w = int(w * scale)
        new_h = int(h * scale)
        processed = cv2.resize(processed, (new_w, new_h), interpolation=cv2.INTER_CUBIC)

    # 2. Noise reduction while preserving edges
    processed = cv2.bilateralFilter(processed, d=7, sigmaColor=50, sigmaSpace=50)

    # 3. Contrast enhancement
    processed = enhance_contrast(processed)

    # 4. Deskew correction
    processed, skew_angle = deskew_image(processed)
    metrics["skew_angle"] = round(skew_angle, 2)

    return processed, metrics
