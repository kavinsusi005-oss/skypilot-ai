"""Desktop control engine for Windows 11."""

from app.computer.controller import DesktopController
from app.computer.screen import MonitorInfo, ScreenCapture, enable_dpi_awareness
from app.computer.windows_win32 import WindowInfo, WindowsManager

__all__ = [
    "DesktopController",
    "MonitorInfo",
    "ScreenCapture",
    "WindowInfo",
    "WindowsManager",
    "enable_dpi_awareness",
]
