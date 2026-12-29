"""Set-of-Marks (SoM) screenshot annotator and action target crosshair overlay."""

from __future__ import annotations

import io
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.agents.schemas import UIElement

_KIND_COLORS: dict[str, tuple[int, int, int]] = {
    "button": (59, 130, 246),      # blue
    "edit": (34, 197, 94),         # emerald
    "input": (34, 197, 94),
    "document": (34, 197, 94),
    "combobox": (20, 184, 166),    # teal
    "hyperlink": (168, 85, 247),   # purple
    "link": (168, 85, 247),
    "menuitem": (245, 158, 11),    # amber
    "menu": (245, 158, 11),
    "tabitem": (14, 165, 233),     # sky
    "checkbox": (236, 72, 153),    # pink
    "dialog": (244, 63, 94),       # rose
}
_DEFAULT_COLOR = (99, 102, 241)


def _get_font(size: int = 12) -> ImageFont.ImageFont:
    for candidate in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def annotate_set_of_marks(
    image: Image.Image,
    elements: list[UIElement],
    *,
    screenshots_dir: Path | None = None,
    save: bool = True,
) -> tuple[Image.Image, bytes, str]:
    """Draw numbered Set-of-Marks boxes onto a copy of the screenshot.

    Returns (annotated PIL image, PNG bytes, saved path).
    """
    canvas = image.convert("RGB").copy()
    draw = ImageDraw.Draw(canvas)
    font = _get_font(12)

    for el in elements:
        if el.mark_id is None:
            continue
        x1 = max(0, el.x)
        y1 = max(0, el.y)
        x2 = min(canvas.width - 1, el.x + max(1, el.width))
        y2 = min(canvas.height - 1, el.y + max(1, el.height))
        if x2 <= x1 or y2 <= y1:
            continue

        color = _KIND_COLORS.get(el.kind.lower(), _DEFAULT_COLOR)
        draw.rectangle((x1, y1, x2, y2), outline=color, width=2)

        tag = str(el.mark_id)
        tw = max(14, len(tag) * 8 + 8)
        th = 16
        bx1 = x1
        by1 = max(0, y1 - th)
        draw.rectangle((bx1, by1, bx1 + tw, by1 + th), fill=color)
        draw.text((bx1 + 4, by1 + 1), tag, fill=(255, 255, 255), font=font)

    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    saved_path = ""
    if save and screenshots_dir:
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        out = screenshots_dir / f"som_{int(time.time() * 1000)}.png"
        out.write_bytes(png_bytes)
        saved_path = str(out)
        _prune_prefix(screenshots_dir, "som_*.png", max_files=30)

    return canvas, png_bytes, saved_path


def draw_action_marker(
    image: Image.Image,
    x: int,
    y: int,
    label: str = "",
    *,
    screenshots_dir: Path | None = None,
) -> str:
    """Draw a high-visibility red target crosshair where the agent just acted."""
    canvas = image.convert("RGB").copy()
    draw = ImageDraw.Draw(canvas)
    font = _get_font(13)
    cx = max(0, min(canvas.width - 1, int(x)))
    cy = max(0, min(canvas.height - 1, int(y)))
    color = (239, 68, 68)

    r = 18
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=color, width=3)
    draw.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), fill=color)
    draw.line((cx - 28, cy, cx + 28, cy), fill=color, width=2)
    draw.line((cx, cy - 28, cx, cy + 28), fill=color, width=2)

    if label:
        tx = min(canvas.width - 160, max(6, cx + 22))
        ty = min(canvas.height - 24, max(6, cy - 12))
        pad_w = max(48, len(label) * 7 + 12)
        draw.rectangle((tx, ty, tx + pad_w, ty + 20), fill=(15, 23, 42), outline=color, width=1)
        draw.text((tx + 6, ty + 3), label[:36], fill=(255, 255, 255), font=font)

    if not screenshots_dir:
        return ""
    screenshots_dir.mkdir(parents=True, exist_ok=True)
    out = screenshots_dir / f"act_{int(time.time() * 1000)}.png"
    canvas.save(out, format="PNG")
    _prune_prefix(screenshots_dir, "act_*.png", max_files=30)
    return str(out)


def _prune_prefix(directory: Path, pattern: str, max_files: int = 30) -> None:
    files = sorted(directory.glob(pattern), key=lambda p: p.stat().st_mtime)
    while len(files) > max_files:
        oldest = files.pop(0)
        try:
            oldest.unlink()
        except OSError:
            break
