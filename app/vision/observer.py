"""Unified screen observer combining capture, Windows UIA, OpenCV, OCR, SoM overlay, and Vision LLM."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from PIL import Image

from app.agents.llm_client import LLMClient
from app.agents.schemas import ScreenObservation, UIElement
from app.computer.controller import DesktopController
from app.computer.uia import get_active_window_elements
from app.memory.store import MemoryStore
from app.vision.analyzer import detect_ui_regions
from app.vision.annotator import annotate_set_of_marks, draw_action_marker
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


def _dedupe_elements(elements: list[UIElement], *, min_dist: int = 18) -> list[UIElement]:
    kept: list[UIElement] = []
    for el in elements:
        cx, cy = el.center
        duplicate = False
        for k in kept:
            kx, ky = k.center
            if abs(cx - kx) < min_dist and abs(cy - ky) < min_dist:
                duplicate = True
                break
        if not duplicate:
            kept.append(el)
    return kept


class ScreenObserver:
    """Builds structured Set-of-Marks ScreenObservation snapshots with UIA + CV + OCR + Vision."""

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
        self._last_annotated_bytes: bytes | None = None
        self._last_raw_bytes: bytes | None = None
        self._last_scale: tuple[float, float] = (1.0, 1.0)
        self._last_monitor_offset: tuple[int, int] = (0, 0)
        self._marks: dict[int, UIElement] = {}

    @property
    def last_image(self) -> Image.Image | None:
        return self._last_image

    @property
    def last_annotated_bytes(self) -> bytes | None:
        return self._last_annotated_bytes or self._last_raw_bytes

    def get_mark(self, mark_id: int) -> UIElement | None:
        return self._marks.get(int(mark_id))

    def list_marks(self) -> list[UIElement]:
        return list(self._marks.values())

    def mark_to_desktop_point(self, mark_id: int) -> tuple[int, int] | None:
        el = self._marks.get(int(mark_id))
        if el is None:
            return None
        cx, cy = el.center
        sx, sy = self._last_scale
        ox, oy = self._last_monitor_offset
        return (ox + int(round(cx * sx)), oy + int(round(cy * sy)))

    def find_mark_by_name(self, name: str) -> UIElement | None:
        target = name.strip().lower()
        if not target:
            return None
        exact = next((el for el in self._marks.values() if el.label.strip().lower() == target), None)
        if exact:
            return exact
        return next((el for el in self._marks.values() if target in el.label.strip().lower()), None)

    def render_action_overlay(self, x: int, y: int, label: str = "") -> str:
        if self._last_image is None:
            return ""
        sx, sy = self._last_scale
        ox, oy = self._last_monitor_offset
        ix = int(round((x - ox) / sx)) if sx > 0 else x
        iy = int(round((y - oy) / sy)) if sy > 0 else y
        return draw_action_marker(
            self._last_image,
            ix,
            iy,
            label=label,
            screenshots_dir=self.controller.screen.screenshots_dir,
        )

    async def observe(
        self,
        *,
        monitor_index: int = 1,
        use_vision_llm: bool = False,
        use_uia: bool = True,
        max_width: int | None = 1280,
        save: bool = True,
    ) -> ScreenObservation:
        img, png_bytes, path, mon = self.controller.screen.capture(
            monitor_index=monitor_index,
            save=save,
            max_width=max_width,
        )
        self._last_image = img
        self._last_raw_bytes = png_bytes
        self._last_scale = (mon.width / float(img.width), mon.height / float(img.height))
        self._last_monitor_offset = (mon.left, mon.top)
        self.controller._last_screenshot_ts = time.monotonic()
        self.controller._last_screenshot_path = path

        active = self.controller.windows.get_active_window()
        active_title = active.title if active else ""

        if self.memory and not use_vision_llm and not use_uia:
            cached = self.memory.get_cached_observation(png_bytes)
            if cached:
                return ScreenObservation(**cached)

        sx_inv = img.width / float(mon.width) if mon.width > 0 else 1.0
        sy_inv = img.height / float(mon.height) if mon.height > 0 else 1.0

        raw_elements: list[UIElement] = []
        sources_used: list[str] = []

        # 1. Windows UI Automation tree (highest accuracy: real control names!)
        if use_uia:
            uia_els = get_active_window_elements(
                max_items=40,
                offset_x=mon.left,
                offset_y=mon.top,
            )
            if uia_els:
                sources_used.append("uia")
                for el in uia_els:
                    raw_elements.append(
                        UIElement(
                            kind=el.kind,
                            label=el.label,
                            x=int(round(el.x * sx_inv)),
                            y=int(round(el.y * sy_inv)),
                            width=max(8, int(round(el.width * sx_inv))),
                            height=max(8, int(round(el.height * sy_inv))),
                            confidence=0.95,
                            source="uia",
                        )
                    )

        # 2. OCR text elements (if Tesseract is installed)
        ocr_text, ocr_elements = self.ocr.extract_text(img)
        if ocr_text:
            sources_used.append("ocr")
            raw_elements.extend(ocr_elements[:20])

        # 3. Vision LLM observation (only if explicitly requested AND vision-capable)
        summary = f"Active window: {active_title or 'Desktop'} ({mon.width}x{mon.height})"
        if use_vision_llm and self.llm and self.llm.is_configured() and self.llm.supports_vision():
            try:
                data = await self.llm.chat_json(
                    [{"role": "user", "content": f"Active window: {active_title}. Screenshot size: {img.width}x{img.height}."}],
                    system_prompt=_VISION_PROMPT,
                    image_bytes=png_bytes,
                )
                summary = str(data.get("summary", summary))
                sources_used.append("vision")
                for raw_el in data.get("elements", [])[:25]:
                    try:
                        raw_elements.append(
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
            except Exception as exc:
                logger.warning("Vision LLM observation failed, falling back to UIA/CV/OCR: %s", exc)

        # 4. OpenCV regions as fallback if UIA found very few controls
        if len(raw_elements) < 12:
            cv_elements = detect_ui_regions(img, max_regions=25)
            if cv_elements:
                sources_used.append("opencv")
                raw_elements.extend(cv_elements)

        # Deduplicate & assign sequential Set-of-Marks IDs (1..45)
        deduped = _dedupe_elements(raw_elements)[:45]
        self._marks = {}
        marked: list[UIElement] = []
        for idx, el in enumerate(deduped, start=1):
            m = el.model_copy(update={"mark_id": idx})
            marked.append(m)
            self._marks[idx] = m

        # Render annotated Set-of-Marks screenshot
        _, ann_bytes, ann_path = annotate_set_of_marks(
            img,
            marked,
            screenshots_dir=self.controller.screen.screenshots_dir,
            save=save,
        )
        self._last_annotated_bytes = ann_bytes

        # Sync marks into controller for click_mark / type_into_mark tools
        self.controller.update_marks(
            {
                mid: (
                    el.label,
                    self._last_monitor_offset[0] + int(round(el.center[0] * self._last_scale[0])),
                    self._last_monitor_offset[1] + int(round(el.center[1] * self._last_scale[1])),
                )
                for mid, el in self._marks.items()
            }
        )

        obs = ScreenObservation(
            timestamp=datetime.now(timezone.utc).isoformat(),
            active_window=active_title,
            width=img.width,
            height=img.height,
            monitor_index=mon.index,
            screenshot_path=path,
            annotated_screenshot_path=ann_path,
            ocr_text=ocr_text[:2000],
            elements=marked,
            vision_summary=summary,
            source="+".join(sources_used) if sources_used else "capture",
        )
        if self.memory:
            self.memory.cache_observation(png_bytes, obs.model_dump())
        return obs
