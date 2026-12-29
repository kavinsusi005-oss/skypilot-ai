"""Computer vision, OCR, and screen observation engine."""

from app.vision.analyzer import compute_image_diff, detect_ui_regions
from app.vision.observer import ScreenObserver
from app.vision.ocr import OCREngine

__all__ = ["OCREngine", "ScreenObserver", "compute_image_diff", "detect_ui_regions"]
