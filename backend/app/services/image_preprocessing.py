import os
from typing import List, Tuple, Dict, Any, Optional
import cv2
import numpy as np
from PIL import Image, ImageOps
import pymupdf

# Lazy-loaded lightweight document orientation classifier (0/90/180/270 degrees)
_ori_classifier = None
_ori_init_attempted = False


def _get_orientation_classifier():
    """Retrieve or initialize the cached PaddleX document orientation classifier."""
    global _ori_classifier, _ori_init_attempted
    if _ori_init_attempted:
        return _ori_classifier
    _ori_init_attempted = True
    try:
        os.environ.setdefault("PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT", "False")
        from paddleocr import DocImgOrientationClassification
        _ori_classifier = DocImgOrientationClassification(model_name="PP-LCNet_x1_0_doc_ori")
    except Exception:
        _ori_classifier = None
    return _ori_classifier


def load_document_pages(file_path: str) -> List[Tuple[int, np.ndarray]]:
    """Load pages from an image or PDF file.
    Returns a list of (page_number, bgr_image_array), 1-indexed.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Document file not found at: {file_path}")

    _, ext = os.path.splitext(file_path.lower())

    if ext == ".pdf":
        return _render_pdf_pages(file_path)
    return _load_single_image(file_path)


def _render_pdf_pages(file_path: str, dpi: int = 300) -> List[Tuple[int, np.ndarray]]:
    """Render each page of a PDF document at 300 DPI into high-resolution BGR images."""
    pages = []
    doc = pymupdf.open(file_path)
    try:
        for idx in range(len(doc)):
            page = doc[idx]
            pix = page.get_pixmap(dpi=dpi)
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
    """Safely load an image on Windows supporting Unicode paths and EXIF orientation."""
    with Image.open(file_path) as pil_img:
        pil_img = ImageOps.exif_transpose(pil_img)
        img_rgb = pil_img.convert("RGB")
        img_np = np.array(img_rgb)
        img_bgr = cv2.cvtColor(img_np, cv2.COLOR_RGB2BGR)
    return [(1, img_bgr)]


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Order 4 polygon vertices as [top-left, top-right, bottom-right, bottom-left]."""
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def correct_perspective(image: np.ndarray) -> Tuple[np.ndarray, bool]:
    """Detect a clear photographed document quadrilateral and warp perspective to top-down view.
    Leaves full-bleed flat scans and digital documents untouched.
    """
    h, w = image.shape[:2]
    img_area = float(h * w)
    if img_area <= 0:
        return image, False

    scale = min(1.0, 800.0 / max(h, w))
    small = cv2.resize(image, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    edges = cv2.dilate(edges, kernel, iterations=1)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return image, False

    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]
    small_area = float(small.shape[0] * small.shape[1])

    for cnt in contours:
        area = cv2.contourArea(cnt)
        area_ratio = area / small_area
        if area_ratio < 0.25 or area_ratio > 0.94:
            continue

        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue

        pts = approx.reshape(4, 2).astype(np.float32) / scale
        rect = _order_quad_points(pts)
        tl, tr, br, bl = rect

        # Ensure it actually has perspective/margin distortion (not an inner table frame)
        top_w = np.linalg.norm(tr - tl)
        bot_w = np.linalg.norm(br - bl)
        left_h = np.linalg.norm(bl - tl)
        right_h = np.linalg.norm(br - tr)
        if min(top_w, bot_w, left_h, right_h) < min(h, w) * 0.35:
            continue

        skew_diff = max(abs(tl[1] - tr[1]), abs(bl[1] - br[1]), abs(tl[0] - bl[0]), abs(tr[0] - br[0]))
        if skew_diff < max(h, w) * 0.025:
            continue

        dst_w = int(round(max(top_w, bot_w)))
        dst_h = int(round(max(left_h, right_h)))
        if dst_w < 100 or dst_h < 100:
            continue

        dst = np.array([[0, 0], [dst_w - 1, 0], [dst_w - 1, dst_h - 1], [0, dst_h - 1]], dtype=np.float32)
        matrix = cv2.getPerspectiveTransform(rect, dst)
        warped = cv2.warpPerspective(
            image,
            matrix,
            (dst_w, dst_h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(255, 255, 255),
        )
        return warped, True

    return image, False


def correct_orientation(image: np.ndarray) -> Tuple[np.ndarray, int]:
    """Detect and correct coarse 90/180/270-degree page rotation when confident."""
    classifier = _get_orientation_classifier()
    if classifier is None:
        return image, 0

    try:
        res = list(classifier.predict(image))
        if not res:
            return image, 0
        labels = res[0].get("label_names", [])
        scores = res[0].get("scores", [])
        if not labels or not scores:
            return image, 0
        angle = int(labels[0])
        score = float(scores[0])
        if score < 0.65 or angle == 0:
            return image, 0
        if angle == 90:
            return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE), 90
        if angle == 180:
            return cv2.rotate(image, cv2.ROTATE_180), 180
        if angle == 270:
            return cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE), 270
    except Exception:
        pass
    return image, 0


def deskew_image(image: np.ndarray, strict: bool = False) -> Tuple[np.ndarray, float]:
    """Estimate fine text-line skew angle using morphological text-band components and rotate to straighten."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape[:2]

    # Downsample large images for fast, consistent skew estimation
    scale = min(1.0, 1000.0 / max(h, w))
    if scale < 1.0:
        small = cv2.resize(gray, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    else:
        small = gray

    thresh = cv2.adaptiveThreshold(
        small, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 11
    )

    # Suppress very long table borders so only text lines contribute to skew
    sh, sw = thresh.shape[:2]
    horiz_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(20, sw // 12), 1))
    vert_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(20, sh // 12)))
    horiz_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, horiz_kernel)
    vert_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, vert_kernel)
    text_mask = cv2.subtract(thresh, cv2.bitwise_or(horiz_lines, vert_lines))

    # Connect characters horizontally into text line blobs
    line_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (19, 3))
    dilated = cv2.dilate(text_mask, line_kernel, iterations=1)
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    angles: List[float] = []
    min_aspect = 3.2 if strict else 2.2
    min_width = 45 if strict else 35
    for cnt in contours:
        rx, ry, rw, rh = cv2.boundingRect(cnt)
        if rw < min_width or rh < 6 or rw < min_aspect * rh:
            continue
        rect = cv2.minAreaRect(cnt)
        ang = rect[-1]
        if rect[1][0] < rect[1][1]:
            ang = ang - 90.0
        if ang < -45.0:
            ang += 90.0
        elif ang > 45.0:
            ang -= 90.0
        if abs(ang) <= 20.0:
            angles.append(ang)

    min_lines = 5 if strict else 3
    if len(angles) < min_lines:
        return image, 0.0

    # Avoid rotating straight bordered Kannada tables due to noisy short-cell variance
    if strict and float(np.std(angles)) > 2.5:
        return image, 0.0

    min_angle = 0.75 if strict else 0.35
    median_angle = float(np.median(angles))
    if min_angle < abs(median_angle) < 20.0:
        center = (w // 2, h // 2)
        matrix = cv2.getRotationMatrix2D(center, median_angle, 1.0)
        rotated = cv2.warpAffine(
            image,
            matrix,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(255, 255, 255),
        )
        return rotated, median_angle
    return image, 0.0


def enhance_contrast(image: np.ndarray, clip_limit: float = 2.0) -> np.ndarray:
    """Apply CLAHE on the Lightness channel in LAB space for local contrast enhancement."""
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=(8, 8))
    cl = clahe.apply(l)
    limg = cv2.merge((cl, a, b))
    return cv2.cvtColor(limg, cv2.COLOR_LAB2BGR)


def _normalize_illumination_and_watermark(image: np.ndarray, suppress_watermark: bool = False) -> np.ndarray:
    """Flatten uneven illumination/shadows and optionally attenuate mid-tone stamp-paper watermarks."""
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)

    # Estimate smooth local background via large morphological close + Gaussian blur
    k_size = max(31, (min(image.shape[:2]) // 20) | 1)
    k_size = min(k_size, 75)
    bg = cv2.medianBlur(l, k_size)
    bg_float = np.maximum(bg.astype(np.float32), 30.0)
    norm_l = np.clip((l.astype(np.float32) / bg_float) * 245.0, 0, 255).astype(np.uint8)

    if suppress_watermark:
        # Attenuate light-gray/mid-tone watermarks softly without eroding anti-aliased text edges
        p10, p95 = np.percentile(norm_l, [5, 95])
        hi = max(p95 - 12.0, 175.0)
        lo = min(p10, 40.0)
        span = max(hi - lo, 60.0)
        stretched = np.clip((norm_l.astype(np.float32) - lo) * (255.0 / span), 0, 255).astype(np.uint8)
        norm_l = stretched

    clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
    cl = clahe.apply(norm_l)
    merged = cv2.merge((cl, a, b))
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


def _enhance_faded_document(image: np.ndarray) -> np.ndarray:
    """Enhance faded or washed-out ink using percentile stretching, CLAHE, and adaptive blending."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    p2, p98 = np.percentile(gray, [2, 98])
    if p98 - p2 > 10:
        stretched = np.clip((gray.astype(np.float32) - p2) * (255.0 / (p98 - p2)), 0, 255).astype(np.uint8)
    else:
        stretched = gray

    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    cl = clahe.apply(stretched)

    # Blend with adaptive Gaussian threshold if text remains very faint
    if float(np.std(cl)) < 48.0:
        adap = cv2.adaptiveThreshold(
            cl, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 12
        )
        blended = cv2.addWeighted(cl, 0.55, adap, 0.45, 0)
        return cv2.cvtColor(blended, cv2.COLOR_GRAY2BGR)

    return cv2.cvtColor(cl, cv2.COLOR_GRAY2BGR)


def _enhance_faded_kannada(image: np.ndarray) -> np.ndarray:
    """Enhance faded Kannada text softly via percentile stretch, mild LAB CLAHE, and gentle sharpening.
    Avoids binary/adaptive thresholding that breaks thin Kannada vowel signs and ottaksharas.
    """
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    p2, p98 = np.percentile(l, [2, 98])
    if p98 - p2 > 8:
        l_stretch = np.clip((l.astype(np.float32) - p2) * (255.0 / (p98 - p2)), 0, 255).astype(np.uint8)
    else:
        l_stretch = l
    l_clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(l_stretch)
    enhanced = cv2.cvtColor(cv2.merge((l_clahe, a, b)), cv2.COLOR_LAB2BGR)
    return _sharpen_text(enhanced, amount=0.35)


def suppress_table_borders(image: np.ndarray) -> np.ndarray:
    """Remove long continuous table horizontal and vertical lines without eroding adjacent character strokes."""
    if image is None or image.size == 0:
        return image
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(255 - gray, 45, 255, cv2.THRESH_BINARY)
    h, w = bw.shape
    h_len = max(40, w // 18)
    v_len = max(40, h // 18)
    h_lines = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1)))
    v_lines = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len)))
    h_mask = cv2.dilate(h_lines, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 3)), iterations=1)
    v_mask = cv2.dilate(v_lines, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 1)), iterations=1)
    # Protect strokes crossing over table lines
    h_above, h_below = np.roll(bw, -4, axis=0), np.roll(bw, 4, axis=0)
    v_left, v_right = np.roll(bw, -4, axis=1), np.roll(bw, 4, axis=1)
    erase = ((h_mask & (~(h_above & h_below))) | (v_mask & (~(v_left & v_right)))) > 0
    out = image.copy()
    out[erase] = (255, 255, 255)
    return out


def _sharpen_text(image: np.ndarray, amount: float = 0.45) -> np.ndarray:
    """Apply subtle unsharp masking to sharpen blurry or upscaled text strokes."""
    gaussian = cv2.GaussianBlur(image, (0, 0), 1.0)
    return cv2.addWeighted(image, 1.0 + amount, gaussian, -amount, 0)


def check_readability(image: np.ndarray) -> Dict[str, Any]:
    """Perform document readability and profile analysis for adaptive preprocessing selection."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape[:2]

    # Measure Laplacian variance on a standardized preview so image dimensions don't distort blur checks
    preview = gray
    if max(h, w) > 1200:
        s = 1200.0 / max(h, w)
        preview = cv2.resize(gray, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)

    laplacian_var = float(cv2.Laplacian(preview, cv2.CV_64F).var())
    mean_brightness = float(np.mean(gray))
    std_brightness = float(np.std(gray))

    p1, p50, p95 = [float(x) for x in np.percentile(preview, [1, 50, 95])]
    # Measure actual ink darkness from non-background pixels (works even on sparse 3-line pages)
    dark_pixels = preview[preview < max(1.0, p50 - 22.0)]
    if len(dark_pixels) >= 20:
        ink_level = float(np.percentile(dark_pixels, 15))
        ink_contrast = p50 - ink_level
    else:
        ink_level = p1
        ink_contrast = p95 - p1
    dynamic_range = ink_contrast

    # Estimate high-frequency grain/salt-and-pepper noise via median residual
    med = cv2.medianBlur(preview, 3)
    residual = np.abs(preview.astype(np.float32) - med.astype(np.float32))
    noise_estimate = float(np.mean(residual))
    # Background-only noise estimate prevents crisp Kannada thin strokes from triggering bilateral blurring
    bg_mask = preview >= max(140.0, p50 - 30.0)
    bg_noise_estimate = float(np.mean(residual[bg_mask])) if np.any(bg_mask) else noise_estimate

    # Detect watermarks / mid-tone clutter / colored stamp ink
    midtone_ratio = float(np.mean((preview >= 85) & (preview <= 210)))
    hsv = cv2.cvtColor(image if max(h, w) <= 1200 else cv2.resize(image, preview.shape[::-1]), cv2.COLOR_BGR2HSV)
    color_stamp_ratio = float(np.mean((hsv[:, :, 1] > 42) & (hsv[:, :, 2] > 40)))

    # Detect uneven illumination across coarse 8x8 regions
    grid = cv2.resize(preview, (64, 64), interpolation=cv2.INTER_AREA)
    blocks = grid.reshape(8, 8, 8, 8).transpose(0, 2, 1, 3).reshape(64, 64)
    block_medians = np.median(blocks, axis=1)
    illumination_std = float(np.std(block_medians))

    is_sharp = laplacian_var >= 30.0
    has_contrast = (std_brightness >= 20.0) or (ink_contrast >= 120.0 and len(dark_pixels) >= 50)
    is_readable = is_sharp and has_contrast

    is_digital_clean = (
        is_sharp
        and has_contrast
        and ink_contrast >= 140.0
        and p50 >= 235.0
        and noise_estimate < 2.2
        and midtone_ratio < 0.12
        and illumination_std < 12.0
        and color_stamp_ratio < 0.03
    )
    is_faded = (not is_digital_clean) and (ink_level > 110.0 or ink_contrast < 105.0)
    is_blurry = laplacian_var < 90.0
    is_low_res = max(h, w) < 1300
    has_watermark_or_stamp = (midtone_ratio >= 0.18) or (color_stamp_ratio >= 0.045)
    has_uneven_illumination = illumination_std >= 15.0
    is_noisy = (not is_digital_clean) and (noise_estimate >= 2.8)

    return {
        "sharpness_score": round(laplacian_var, 2),
        "mean_brightness": round(mean_brightness, 2),
        "contrast_score": round(std_brightness, 2),
        "dynamic_range": round(dynamic_range, 2),
        "noise_estimate": round(noise_estimate, 2),
        "bg_noise_estimate": round(bg_noise_estimate, 2),
        "illumination_std": round(illumination_std, 2),
        "is_readable": is_readable,
        "is_digital_clean": is_digital_clean,
        "is_faded": is_faded,
        "is_blurry": is_blurry,
        "is_low_res": is_low_res,
        "has_watermark_or_stamp": has_watermark_or_stamp,
        "has_uneven_illumination": has_uneven_illumination,
        "is_noisy": is_noisy,
    }


def preprocess_image(image: np.ndarray, language: str = "ka+en") -> Tuple[np.ndarray, Dict[str, Any]]:
    """Document-adaptive OpenCV preprocessing pipeline with Kannada stroke-preserving branch:
    - For language == 'en': preserves the proven English preprocessing pipeline untouched.
    - For language in ('ka', 'ka+en'): protects thin Kannada vowel marks/ottaksharas by using
      background-only noise checks, preserving high-DPI scans up to 3600px, upscaling small scans,
      using soft non-threshold faded enhancement, and requiring strict deskew consensus.
    """
    metrics = check_readability(image)
    applied: List[str] = []
    processed = image.copy()
    is_kannada_mode = (language or "ka+en").strip().lower() != "en"

    # 1. Perspective correction for photographed/angled sheets
    if not metrics["is_digital_clean"]:
        processed, persp_applied = correct_perspective(processed)
        if persp_applied:
            applied.append("perspective_correction")

    # 2. Coarse orientation correction (90/180/270 degrees)
    processed, ori_angle = correct_orientation(processed)
    metrics["orientation_corrected_deg"] = ori_angle
    if ori_angle != 0:
        applied.append(f"orientation_{ori_angle}")

    # 3. Intelligent resolution scaling
    h, w = processed.shape[:2]
    max_dim = max(h, w)
    if is_kannada_mode:
        if max_dim < 1250:
            target_max = min(2200, max(1600, int(round(max_dim * 1.65))))
            scale = target_max / max_dim
            processed = cv2.resize(
                processed,
                (int(round(w * scale)), int(round(h * scale))),
                interpolation=cv2.INTER_CUBIC,
            )
            applied.append("upscale_cubic")
        elif max_dim > 3600:
            scale = 3400.0 / max_dim
            processed = cv2.resize(
                processed,
                (int(round(w * scale)), int(round(h * scale))),
                interpolation=cv2.INTER_AREA,
            )
            applied.append("downscale_area")
    else:
        if max_dim < 1400:
            target_max = min(2000, max(1500, int(round(max_dim * 1.6))))
            scale = target_max / max_dim
            processed = cv2.resize(
                processed,
                (int(round(w * scale)), int(round(h * scale))),
                interpolation=cv2.INTER_CUBIC,
            )
            applied.append("upscale_cubic")
        elif max_dim > 2800:
            scale = 2600.0 / max_dim
            processed = cv2.resize(
                processed,
                (int(round(w * scale)), int(round(h * scale))),
                interpolation=cv2.INTER_AREA,
            )
            applied.append("downscale_area")

    # 4. Selective document-condition enhancement (stroke-preserving for Kannada)
    if is_kannada_mode:
        clean_for_kannada = metrics["is_digital_clean"] or (
            metrics["is_readable"]
            and not metrics["is_faded"]
            and not metrics["has_watermark_or_stamp"]
            and not metrics["has_uneven_illumination"]
            and metrics["bg_noise_estimate"] < 3.5
            and metrics["contrast_score"] >= 35.0
        )
        if clean_for_kannada:
            applied.append("clean_digital_bypass")
        else:
            if metrics["bg_noise_estimate"] >= 3.8:
                processed = cv2.fastNlMeansDenoisingColored(processed, None, 4, 4, 7, 17)
                applied.append("gentle_nlm_denoise")

            if metrics["has_watermark_or_stamp"] or metrics["has_uneven_illumination"]:
                processed = _normalize_illumination_and_watermark(
                    processed, suppress_watermark=metrics["has_watermark_or_stamp"]
                )
                applied.append("illumination_watermark_norm")
            elif metrics["is_faded"]:
                processed = _enhance_faded_kannada(processed)
                applied.append("faded_kannada_soft")
            elif metrics["contrast_score"] < 45.0:
                processed = enhance_contrast(processed, clip_limit=1.6)
                applied.append("clahe_contrast")

            if metrics["is_blurry"] or metrics["is_low_res"]:
                processed = _sharpen_text(processed, amount=0.35)
                applied.append("unsharp_mask")

        processed, skew_angle = deskew_image(processed, strict=True)
        metrics["skew_angle"] = round(skew_angle, 2)
        if abs(skew_angle) > 0.75:
            applied.append("deskew")
    else:
        if metrics["is_digital_clean"]:
            applied.append("clean_digital_bypass")
        else:
            if metrics["is_noisy"]:
                processed = cv2.bilateralFilter(processed, d=5, sigmaColor=35, sigmaSpace=35)
                applied.append("bilateral_denoise")

            if metrics["has_watermark_or_stamp"] or metrics["has_uneven_illumination"]:
                processed = _normalize_illumination_and_watermark(
                    processed, suppress_watermark=metrics["has_watermark_or_stamp"]
                )
                applied.append("illumination_watermark_norm")
            elif metrics["is_faded"]:
                processed = _enhance_faded_document(processed)
                applied.append("faded_clahe_adaptive")
            elif metrics["contrast_score"] < 55.0:
                processed = enhance_contrast(processed, clip_limit=2.0)
                applied.append("clahe_contrast")

            if metrics["is_blurry"] or metrics["is_low_res"]:
                processed = _sharpen_text(processed, amount=0.4)
                applied.append("unsharp_mask")

        # 5. Fine deskew correction
        processed, skew_angle = deskew_image(processed)
        metrics["skew_angle"] = round(skew_angle, 2)
        if abs(skew_angle) > 0.35:
            applied.append("deskew")

    metrics["preprocessing_applied"] = applied
    return processed, metrics
