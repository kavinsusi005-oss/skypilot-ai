"""OCR wrapper using Tesseract with automatic Windows path detection."""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

from PIL import Image

from app.agents.schemas import UIElement

logger = logging.getLogger("skypilot.vision.ocr")

_COMMON_WINDOWS_PATHS = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
)


def find_tesseract(configured_path: str = "") -> str | None:
    if configured_path and Path(configured_path).exists():
        return configured_path
    found = shutil.which("tesseract")
    if found:
        return found
    if os.name == "nt":
        for candidate in _COMMON_WINDOWS_PATHS:
            if Path(candidate).exists():
                return candidate
    return None


class OCREngine:
    """Extracts visible text and bounding boxes from desktop screenshots."""

    def __init__(self, tesseract_cmd: str = "") -> None:
        self.tesseract_cmd = find_tesseract(tesseract_cmd)

    @property
    def is_available(self) -> bool:
        if not self.tesseract_cmd:
            return False
        try:
            import pytesseract  # noqa: F401

            return True
        except ImportError:
            return False

    def status_message(self) -> str:
        if self.is_available:
            return f"Tesseract OCR ready ({self.tesseract_cmd})"
        return (
            "Tesseract OCR binary not detected. Install Tesseract-OCR for offline OCR "
            "or rely on a Vision-capable LLM provider."
        )

    def extract_text(self, image: Image.Image) -> tuple[str, list[UIElement]]:
        if not self.is_available:
            return "", []
        try:
            import pytesseract

            pytesseract.pytesseract.tesseract_cmd = self.tesseract_cmd
            data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
            words: list[str] = []
            elements: list[UIElement] = []
            n = len(data.get("text", []))
            for i in range(n):
                text = (data["text"][i] or "").strip()
                if not text:
                    continue
                try:
                    conf_raw = float(data["conf"][i])
                except (ValueError, TypeError):
                    conf_raw = 0.0
                if conf_raw < 40:
                    continue
                words.append(text)
                elements.append(
                    UIElement(
                        kind="text",
                        label=text,
                        x=int(data["left"][i]),
                        y=int(data["top"][i]),
                        width=int(data["width"][i]),
                        height=int(data["height"][i]),
                        confidence=min(1.0, max(0.0, conf_raw / 100.0)),
                        source="ocr",
                    )
                )
            return " ".join(words), elements
        except Exception as exc:
            logger.warning("OCR extraction failed: %s", exc)
            return "", []
