"""Unified screen observer combining capture, OpenCV UI detection, OCR, and Vision LLM."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from PIL import Image

from app.agents.llm_client import LLMClient
from app.agents.schemas import ScreenObservation, UIElement
from app.computer.controller import DesktopController
from app.memory.store import MemoryStore
from app.vision.analyzer import detect_ui_regions
from app.vision.ocr import OCREngine

logger = logging.getLogger("skypilot.vision.observer")

_VISION_PROMPT = """Analyze this Windows 11 desktop screenshot.
Identify visible buttons, text fields, menus, dialogs, and key UI states.
Return strictly valid JSON:
{
  "summary": "Concise description of what is on screen",
  "elements": [
    {"kind": "button|input|menu|dialog|link|text", "label": "visible text", "x": 100, "y": 200, "width": 80, "height": 30, "confidence": 0.9}
  ]
}"""


class ScreenObserver:
    """Builds structured ScreenObservation snapshots with caching."""

    def __init__(
        self,
        controller: DesktopController,
        ocr: OCREngine,
        llm: LLMClient | None = None,
        memory: MemoryStore | None = None,
    ) -> None:
        self.controller = controller
        self.ocr = ocr
        self.llm = llm
        self.memory = memory
        self._last_image: Image.Image | None = None

    @property
    def last_image(self) -> Image.Image | None:
        return self._last_image

    async def observe(
        self,
        *,
        monitor_index: int = 1,
        use_vision_llm: bool = False,
        max_width: int | None = 1280,
        save: bool = True,
    ) -> ScreenObservation:
        img, png_bytes, path, mon = self.controller.screen.capture(
            monitor_index=monitor_index,
            save=save,
            max_width=max_width,
        )
        self._last_image = img
        self.controller._last_screenshot_ts = time.monotonic()
        self.controller._last_screenshot_path = path

        active = self.controller.windows.get_active_window()
        active_title = active.title if active else ""

        if self.memory and not use_vision_llm:
            cached = self.memory.get_cached_observation(png_bytes)
            if cached:
                return ScreenObservation(**cached)

        cv_elements = detect_ui_regions(img)
        ocr_text, ocr_elements = self.ocr.extract_text(img)

        elements: list[UIElement] = []
        summary = f"Active window: {active_title or 'Desktop'} ({img.width}x{img.height})"
        source = "opencv+ocr" if ocr_text else "opencv"

        if use_vision_llm and self.llm and self.llm.is_configured():
            try:
                data = await self.llm.chat_json(
                    [{"role": "user", "content": f"Active window: {active_title}. Screenshot size: {img.width}x{img.height}."}],
                    system_prompt=_VISION_PROMPT,
                    image_bytes=png_bytes,
                )
                summary = str(data.get("summary", summary))
                for raw_el in data.get("elements", [])[:40]:
                    try:
                        elements.append(
                            UIElement(
                                kind=str(raw_el.get("kind", "element")),
                                label=str(raw_el.get("label", "")),
                                x=int(raw_el.get("x", 0)),
                                y=int(raw_el.get("y", 0)),
                                width=int(raw_el.get("width", 40)),
                                height=int(raw_el.get("height", 24)),
                                confidence=float(raw_el.get("confidence", 0.75)),
                                source="vision",
                            )
                        )
                    except (TypeError, ValueError):
                        continue
                source = "vision"
            except Exception as exc:
                logger.warning("Vision LLM observation failed, falling back to local CV/OCR: %s", exc)

        elements.extend(ocr_elements[:25])
        elements.extend(cv_elements[:25])

        obs = ScreenObservation(
            timestamp=datetime.now(timezone.utc).isoformat(),
            active_window=active_title,
            width=img.width,
            height=img.height,
            monitor_index=mon.index,
            screenshot_path=path,
            ocr_text=ocr_text[:2000],
            elements=elements,
            vision_summary=summary,
            source=source,
        )
        if self.memory:
            self.memory.cache_observation(png_bytes, obs.model_dump())
        return obs
