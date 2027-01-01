"""Reusable PySide6 widgets: chat bubbles, screenshot preview, timeline items, confirmation bridge."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.security.permissions import RiskLevel


class MessageBubble(QFrame):
    """Styled conversation bubble for user, assistant, or system messages."""

    def __init__(self, role: str, text: str, *, badge: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        if role == "user":
            self.setObjectName("UserBubble")
        elif role == "assistant":
            self.setObjectName("AssistantBubble")
        else:
            self.setObjectName("SystemBubble")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(4)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        who = "You" if role == "user" else ("SKYPILOT AI" if role == "assistant" else "System")
        who_lbl = QLabel(who)
        who_lbl.setStyleSheet(
            "font-size: 11px; font-weight: 700; font-family: 'Consolas', monospace; color: "
            + ("#00ff88;" if role == "user" else "#00d4ff;" if role == "assistant" else "#5ab8cc;")
        )
        header.addWidget(who_lbl)
        if badge:
            badge_lbl = QLabel(badge)
            badge_lbl.setStyleSheet(
                "font-size: 10px; padding: 1px 6px; border-radius: 6px; "
                "background: #022233; color: #8ffcff; border: 1px solid #0d4a66;"
            )
            header.addWidget(badge_lbl)
        header.addStretch(1)
        layout.addLayout(header)

        body = QLabel(text)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setStyleSheet("background: transparent; color: #e2fbff; font-size: 13px;")
        layout.addWidget(body)


class ScreenshotPreview(QFrame):
    """Displays the latest captured desktop or browser screenshot scaled cleanly."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._pixmap: QPixmap | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        self.image_label = QLabel("No screenshot captured yet.\nClick 'Capture Now' to observe the desktop.")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumHeight(180)
        self.image_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.image_label.setStyleSheet("color: #7c8799; font-size: 12px; background: #101217; border-radius: 6px;")
        layout.addWidget(self.image_label)

        self.meta_label = QLabel("Idle")
        self.meta_label.setStyleSheet("color: #8b95a7; font-size: 11px;")
        layout.addWidget(self.meta_label)

    def set_screenshot(self, path: str, meta: str = "") -> None:
        p = Path(path)
        if not p.exists():
            return
        pix = QPixmap(str(p))
        if pix.isNull():
            return
        self._pixmap = pix
        self._rescale()
        self.meta_label.setText(meta or p.name)

    def _rescale(self) -> None:
        if self._pixmap is None:
            return
        target = self.image_label.size()
        if target.width() < 20 or target.height() < 20:
            return
        scaled = self._pixmap.scaled(
            target,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.image_label.setPixmap(scaled)

    def resizeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().resizeEvent(event)
        self._rescale()


class TimelineEntry(QFrame):
    """Displays a single OBSERVE/PLAN/ACT/VERIFY/REPLAN event card."""

    _PHASE_COLORS = {
        "OBSERVE": "#38bdf8",
        "PLAN": "#a78bfa",
        "ACT": "#60a5fa",
        "TOOL": "#34d399",
        "VERIFY": "#fbbf24",
        "REPLAN": "#fb923c",
        "ERROR": "#f87171",
        "DONE": "#4ade80",
    }

    def __init__(self, phase: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        color = self._PHASE_COLORS.get(phase.upper(), "#94a3b8")
        self.setStyleSheet(
            f"QFrame {{ background: #191d25; border-left: 3px solid {color}; border-radius: 6px; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(2)

        tag = QLabel(phase.upper())
        tag.setStyleSheet(f"color: {color}; font-size: 10px; font-weight: 700; border: none; background: transparent;")
        layout.addWidget(tag)

        desc = QLabel(text)
        desc.setWordWrap(True)
        desc.setStyleSheet("color: #dbe2ec; font-size: 12px; border: none; background: transparent;")
        layout.addWidget(desc)


class PermissionPromptBridge(QObject):
    """Marshals high-risk confirmation requests safely from worker threads to the Qt GUI thread."""

    prompt_requested = Signal(str, str, str)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._parent_widget = parent
        self._event = threading.Event()
        self._approved = False
        self.prompt_requested.connect(self._show_dialog)

    def ask(self, tool_name: str, description: str, risk: RiskLevel, _payload: dict[str, Any]) -> bool:
        self._event.clear()
        self._approved = False
        self.prompt_requested.emit(tool_name, description, risk.value)
        self._event.wait(timeout=120.0)
        return self._approved

    def _show_dialog(self, tool_name: str, description: str, risk: str) -> None:
        box = QMessageBox(self._parent_widget)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(f"Permission Required — {risk.upper()} Risk")
        box.setText(f"SKYPILOT AI wants to execute: {tool_name}")
        box.setInformativeText(description)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        self._approved = box.exec() == QMessageBox.StandardButton.Yes
        self._event.set()
