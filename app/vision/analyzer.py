"""OpenCV-based UI region detection and screenshot change verification."""

from __future__ import annotations

import logging

import numpy as np
from PIL import Image

from app.agents.schemas import UIElement

logger = logging.getLogger("skypilot.vision.analyzer")


def _pil_to_bgr(image: Image.Image) -> np.ndarray:
    arr = np.array(image.convert("RGB"))
    return arr[:, :, ::-1].copy()


def detect_ui_regions(image: Image.Image, *, max_regions: int = 40) -> list[UIElement]:
    """Detect rectangular UI candidates (buttons, text fields, dialogs) using OpenCV."""
    try:
        import cv2
    except ImportError:
        logger.debug("OpenCV not installed; skipping local UI contour detection.")
        return []

    bgr = _pil_to_bgr(image)
    h_img, w_img = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    edges = cv2.Canny(blurred, 40, 120)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 3))
    dilated = cv2.dilate(edges, kernel, iterations=1)

    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidates: list[UIElement] = []

    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        if w < 24 or h < 14:
            continue
        if w > w_img * 0.92 and h > h_img * 0.92:
            continue
        area = w * h
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.03 * peri, True)
        aspect = w / float(h)

        if w > w_img * 0.25 and h > h_img * 0.2:
            kind = "dialog"
        elif aspect >= 3.2 and 18 <= h <= 64:
            kind = "input"
        elif 1.2 <= aspect <= 8.0 and 18 <= h <= 72:
            kind = "button"
        else:
            kind = "panel"

        confidence = 0.72 if len(approx) == 4 else 0.55
        if area < 400:
            confidence *= 0.8

        candidates.append(
            UIElement(
                kind=kind,
                label=f"{kind}@{x + w // 2},{y + h // 2}",
                x=int(x),
                y=int(y),
                width=int(w),
                height=int(h),
                confidence=round(min(1.0, confidence), 2),
                source="opencv",
            )
        )

    candidates.sort(key=lambda e: (e.confidence, e.width * e.height), reverse=True)
    return candidates[:max_regions]


def compute_image_diff(before: Image.Image, after: Image.Image) -> float:
    """Return normalized visual change ratio in [0.0, 1.0] between two screenshots."""
    a = np.asarray(before.convert("L").resize((320, 180)), dtype=np.float32)
    b = np.asarray(after.convert("L").resize((320, 180)), dtype=np.float32)
    diff = np.abs(a - b)
    changed_pixels = np.count_nonzero(diff > 12.0)
    return float(changed_pixels) / float(a.size)
