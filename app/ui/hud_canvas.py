"""Mark-XXXIX-OR inspired animated HUD orb, live telemetry bars, and drag-and-drop file zone."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QPainter,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

# Color tokens matching Mark-XXXIX-OR futuristic cyan HUD
HUD_BG = "#00060a"
HUD_PANEL = "#010d14"
HUD_BORDER = "#0d3347"
HUD_BORDER_BRIGHT = "#1a5c7a"
HUD_PRI = "#00d4ff"
HUD_GREEN = "#00ff88"
HUD_AMBER = "#ffcc00"
HUD_ORANGE = "#ff6b00"
HUD_RED = "#ff3355"
HUD_TEXT_DIM = "#4a9aaa"

_STATE_COLORS = {
    "IDLE": HUD_PRI,
    "LISTENING": HUD_GREEN,
    "THINKING": HUD_AMBER,
    "ACTING": HUD_ORANGE,
    "SPEAKING": "#38f9d7",
    "STOPPED": HUD_RED,
}


class HudOrbWidget(QWidget):
    """Compact animated JARVIS / Mark-XXXIX-OR rotating ring core."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = "IDLE"
        self._angle = 0.0
        self._pulse = 0.0
        self.setFixedHeight(148)
        self.setMinimumWidth(148)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)  # ~30 FPS, lightweight CPU

    def set_state(self, state: str) -> None:
        self._state = state.upper() if state else "IDLE"
        self.update()

    def _tick(self) -> None:
        speed = 2.8 if self._state in ("THINKING", "ACTING", "SPEAKING") else 0.9
        self._angle = (self._angle + speed) % 360.0
        self._pulse = (self._pulse + (0.14 if self._state != "IDLE" else 0.05)) % (2 * math.pi)
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[no-untyped-def]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        radius = min(w, h) * 0.42

        accent = QColor(_STATE_COLORS.get(self._state, HUD_PRI))
        glow_alpha = 70 + int(35 * math.sin(self._pulse))

        # Background glow
        grad = QRadialGradient(QPointF(cx, cy), radius * 1.15)
        g_col = QColor(accent)
        g_col.setAlpha(glow_alpha)
        grad.setColorAt(0.0, g_col)
        grad.setColorAt(0.65, QColor(0, 20, 32, 40))
        grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setBrush(grad)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), radius * 1.15, radius * 1.15)

        # Outer thin ring
        r1 = radius
        p.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(QColor(accent.red(), accent.green(), accent.blue(), 110), 1.4)
        p.setPen(pen)
        p.drawEllipse(QRectF(cx - r1, cy - r1, r1 * 2, r1 * 2))

        # Rotating arc segments
        r2 = radius * 0.84
        pen2 = QPen(accent, 2.4)
        pen2.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen2)
        rect2 = QRectF(cx - r2, cy - r2, r2 * 2, r2 * 2)
        for offset in (0, 120, 240):
            p.drawArc(rect2, int((self._angle + offset) * 16), int(62 * 16))

        # Counter-rotating dashed inner ring
        r3 = radius * 0.64
        pen3 = QPen(QColor(accent.red(), accent.green(), accent.blue(), 180), 1.8)
        pen3.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen3)
        rect3 = QRectF(cx - r3, cy - r3, r3 * 2, r3 * 2)
        p.drawArc(rect3, int((-self._angle * 1.4) * 16), int(360 * 16))

        # Pulsing center core
        core_r = radius * (0.28 + 0.04 * math.sin(self._pulse))
        c_grad = QRadialGradient(QPointF(cx, cy), core_r)
        c_grad.setColorAt(0.0, QColor(220, 252, 255, 220))
        c_grad.setColorAt(0.6, QColor(accent.red(), accent.green(), accent.blue(), 150))
        c_grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 10))
        p.setBrush(c_grad)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), core_r, core_r)

        # State label below core
        p.setPen(accent)
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.drawText(QRectF(0, h - 18, w, 16), Qt.AlignmentFlag.AlignCenter, f"◉ {self._state}")


class MetricBar(QWidget):
    """Compact glowing HUD metric bar (CPU, MEM, NET, DISK)."""

    def __init__(self, label: str, color: str = HUD_PRI, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._label = label
        self._color = QColor(color)
        self._pct = 0.0
        self._val_text = "--"
        self.setFixedHeight(28)

    def set_value(self, pct: float, text: str) -> None:
        self._pct = max(0.0, min(100.0, float(pct)))
        self._val_text = text
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[no-untyped-def]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()

        p.setFont(QFont("Consolas", 7, QFont.Weight.Bold))
        p.setPen(QColor(HUD_TEXT_DIM))
        p.drawText(QRectF(0, 0, w * 0.5, 13), Qt.AlignmentFlag.AlignLeft, self._label)

        p.setPen(self._color)
        p.drawText(QRectF(w * 0.4, 0, w * 0.6, 13), Qt.AlignmentFlag.AlignRight, self._val_text)

        bar_y = 16
        bar_h = 6
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#011824"))
        p.drawRoundedRect(QRectF(0, bar_y, w, bar_h), 3, 3)

        fill_w = w * (self._pct / 100.0)
        if fill_w > 1:
            p.setBrush(self._color)
            p.drawRoundedRect(QRectF(0, bar_y, fill_w, bar_h), 3, 3)


class FileDropZone(QFrame):
    """Drag-and-drop / click-to-browse file loader inspired by Mark-XXXIX-OR."""

    file_loaded = Signal(str)
    file_cleared = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._current_path: str = ""
        self._set_idle_style()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)
        self._label = QLabel("📂 Drop file or click to attach (code, PDF, txt, JSON)")
        self._label.setWordWrap(True)
        self._label.setStyleSheet("color: #5ab8cc; font-size: 11px; border: none; background: transparent;")
        layout.addWidget(self._label, 1)

        self._clear_lbl = QLabel("")
        self._clear_lbl.setStyleSheet("color: #ff6b6b; font-size: 11px; font-weight: 700; border: none; background: transparent;")
        layout.addWidget(self._clear_lbl)

    def _set_idle_style(self) -> None:
        self.setStyleSheet(
            "QFrame { background: #010f18; border: 1px dashed #1a5c7a; border-radius: 6px; }"
            "QFrame:hover { border-color: #00d4ff; background: #021826; }"
        )

    def current_file(self) -> str:
        return self._current_path

    def clear_file(self) -> None:
        self._current_path = ""
        self._label.setText("📂 Drop file or click to attach (code, PDF, txt, JSON)")
        self._clear_lbl.setText("")
        self.file_cleared.emit()

    def mousePressEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if self._current_path and event.position().x() > self.width() - 32:
            self.clear_file()
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Attach File for SKYPILOT AI",
            "",
            "All Files (*.*);;Text/Code (*.py *.js *.ts *.html *.css *.java *.c *.cpp *.json *.md *.txt *.csv);;PDF (*.pdf)",
        )
        if path:
            self._accept_file(path)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setStyleSheet("QFrame { background: #032234; border: 1.5px solid #00d4ff; border-radius: 6px; }")

    def dragLeaveEvent(self, _event) -> None:  # type: ignore[no-untyped-def]
        self._set_idle_style()

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_idle_style()
        urls = event.mimeData().urls()
        if urls:
            local = urls[0].toLocalFile()
            if local:
                self._accept_file(local)

    def _accept_file(self, path: str) -> None:
        p = Path(path)
        if not p.is_file():
            return
        self._current_path = str(p)
        size_kb = p.stat().st_size / 1024.0
        self._label.setText(f"📄 {p.name} ({size_kb:.1f} KB)")
        self._clear_lbl.setText("✕")
        self.file_loaded.emit(str(p))


def read_file_context(path: str, max_chars: int = 3500) -> str:
    """Read safe text preview of an attached file to send as prompt context."""
    p = Path(path)
    if not p.is_file():
        return ""
    text_exts = {
        ".txt", ".md", ".py", ".js", ".ts", ".jsx", ".tsx", ".json", ".yaml", ".yml",
        ".toml", ".ini", ".cfg", ".csv", ".html", ".css", ".java", ".c", ".cpp", ".h", ".sql", ".log",
    }
    if p.suffix.lower() in text_exts:
        try:
            body = p.read_text(encoding="utf-8", errors="replace")
            return f"Filename: {p.name}\nPath: {p}\nContent:\n{body[:max_chars]}"
        except OSError:
            return f"Filename: {p.name} (could not read file)."
    return f"Attached file: {p.name} ({p.stat().st_size} bytes, path={p})."
