"""Multi-monitor screenshot capture and DPI coordinate scaling helpers."""

from __future__ import annotations

import io
import logging
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

logger = logging.getLogger("skypilot.computer.screen")


@dataclass(frozen=True)
class MonitorInfo:
    index: int
    left: int
    top: int
    width: int
    height: int
    scale_x: float = 1.0
    scale_y: float = 1.0

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    def to_dict(self) -> dict[str, int | float]:
        return {
            "index": self.index,
            "left": self.left,
            "top": self.top,
            "width": self.width,
            "height": self.height,
            "scale_x": self.scale_x,
            "scale_y": self.scale_y,
        }


def enable_dpi_awareness() -> None:
    """Enable per-monitor DPI awareness on Windows so coordinates align accurately."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        # PROCESS_PER_MONITOR_DPI_AWARE = 2
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            import ctypes

            ctypes.windll.user32.SetProcessDPIAware()
        except Exception as exc:
            logger.debug("Could not enable DPI awareness: %s", exc)


class ScreenCapture:
    """Fast multi-monitor screen capture with coordinate scaling."""

    def __init__(self, screenshots_dir: Path | None = None) -> None:
        self.screenshots_dir = screenshots_dir
        if self.screenshots_dir:
            self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        enable_dpi_awareness()

    def list_monitors(self) -> list[MonitorInfo]:
        try:
            import mss

            mss_cls = getattr(mss, "MSS", mss.mss)
            with mss_cls() as sct:
                monitors: list[MonitorInfo] = []
                # index 0 is virtual bounding box across all monitors
                for idx, mon in enumerate(sct.monitors):
                    if idx == 0 and len(sct.monitors) > 1:
                        continue
                    monitors.append(
                        MonitorInfo(
                            index=idx,
                            left=int(mon["left"]),
                            top=int(mon["top"]),
                            width=int(mon["width"]),
                            height=int(mon["height"]),
                            scale_x=1.0,
                            scale_y=1.0,
                        )
                    )
                if monitors:
                    return monitors
        except Exception as exc:
            logger.debug("mss list_monitors fallback: %s", exc)

        return [MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, scale_x=1.0, scale_y=1.0)]

    def get_monitor(self, monitor_index: int = 1) -> MonitorInfo:
        monitors = self.list_monitors()
        for mon in monitors:
            if mon.index == monitor_index:
                return mon
        return monitors[0]

    def scale_point(
        self,
        x: int | float,
        y: int | float,
        *,
        source_size: tuple[int, int] | None = None,
        monitor_index: int = 1,
    ) -> tuple[int, int]:
        """Map coordinates from a resized image or relative monitor space into global desktop coordinates."""
        mon = self.get_monitor(monitor_index)
        if source_size and source_size[0] > 0 and source_size[1] > 0:
            sx = mon.width / float(source_size[0])
            sy = mon.height / float(source_size[1])
            gx = mon.left + int(round(x * sx))
            gy = mon.top + int(round(y * sy))
        else:
            gx = mon.left + int(round(x)) if mon.left != 0 and x < mon.width else int(round(x))
            gy = mon.top + int(round(y)) if mon.top != 0 and y < mon.height else int(round(y))

        gx = max(mon.left, min(mon.right - 1, gx))
        gy = max(mon.top, min(mon.bottom - 1, gy))
        return gx, gy

    def capture(
        self,
        *,
        monitor_index: int = 1,
        region: tuple[int, int, int, int] | None = None,
        save: bool = True,
        max_width: int | None = None,
    ) -> tuple[Image.Image, bytes, str, MonitorInfo]:
        """Capture a screenshot. Returns (PIL Image, PNG bytes, saved path, MonitorInfo)."""
        mon = self.get_monitor(monitor_index)
        img: Image.Image | None = None

        try:
            import mss

            mss_cls = getattr(mss, "MSS", mss.mss)
            with mss_cls() as sct:
                if region:
                    left, top, width, height = region
                    grab_box = {"left": left, "top": top, "width": width, "height": height}
                else:
                    idx = monitor_index if monitor_index < len(sct.monitors) else 1
                    grab_box = sct.monitors[idx]
                shot = sct.grab(grab_box)
                img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        except Exception as exc:
            logger.warning("mss capture failed (%s); falling back to PIL ImageGrab", exc)
            try:
                from PIL import ImageGrab

                bbox = None
                if region:
                    bbox = (region[0], region[1], region[0] + region[2], region[1] + region[3])
                img = ImageGrab.grab(bbox=bbox, all_screens=(monitor_index == 0)).convert("RGB")
            except Exception as exc2:
                raise RuntimeError(f"Failed to capture screenshot: {exc2}") from exc2

        if max_width and img.width > max_width:
            ratio = max_width / float(img.width)
            new_h = max(1, int(round(img.height * ratio)))
            img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        png_bytes = buf.getvalue()

        saved_path = ""
        if save and self.screenshots_dir:
            filename = f"shot_{int(time.time() * 1000)}.png"
            out = self.screenshots_dir / filename
            out.write_bytes(png_bytes)
            saved_path = str(out)
            self._prune_old_screenshots(max_files=50)

        return img, png_bytes, saved_path, mon

    def _prune_old_screenshots(self, max_files: int = 50) -> None:
        if not self.screenshots_dir:
            return
        files = sorted(self.screenshots_dir.glob("shot_*.png"), key=lambda p: p.stat().st_mtime)
        while len(files) > max_files:
            oldest = files.pop(0)
            try:
                oldest.unlink()
            except OSError:
                break
