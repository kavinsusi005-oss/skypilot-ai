"""Desktop Control Engine implementing all mouse, keyboard, screenshot, and window tools."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

from app.computer.screen import MonitorInfo, ScreenCapture
from app.computer.windows_win32 import WindowsManager
from app.security.permissions import PermissionManager

logger = logging.getLogger("skypilot.computer.controller")


def _get_pyautogui() -> Any:
    import pyautogui

    pyautogui.FAILSAFE = True  # moving mouse to top-left corner aborts immediately
    pyautogui.PAUSE = 0.05
    return pyautogui


class DesktopController:
    """High-level safe wrapper around PyAutoGUI, mss, and WindowsManager."""

    def __init__(
        self,
        permissions: PermissionManager,
        screenshots_dir: Path | None = None,
        *,
        require_fresh_screenshot: bool = True,
        screenshot_max_age_sec: float = 30.0,
    ) -> None:
        self.permissions = permissions
        self.screen = ScreenCapture(screenshots_dir=screenshots_dir)
        self.windows = WindowsManager()
        self.require_fresh_screenshot = require_fresh_screenshot
        self.screenshot_max_age_sec = screenshot_max_age_sec
        self._last_screenshot_ts: float = 0.0
        self._last_screenshot_path: str = ""
        self._last_monitor_size: tuple[int, int] | None = None
        self._active_monitor: int = 1
        self._marks: dict[int, tuple[str, int, int]] = {}  # mark_id -> (label, global_x, global_y)

    def update_marks(self, marks: dict[int, tuple[str, int, int]]) -> None:
        self._marks = dict(marks)

    def click_mark(self, mark_id: int, button: str = "left") -> dict[str, Any]:
        mid = int(mark_id)
        if mid not in self._marks:
            raise ValueError(f"Unknown mark_id {mid}. Observe the screen first to refresh element marks.")
        label, gx, gy = self._marks[mid]
        self.permissions.check_permission("computer", "click", {"mark_id": mid, "label": label, "x": gx, "y": gy, "button": button})
        pag = _get_pyautogui()
        pag.click(x=gx, y=gy, button=button)
        return {"action": "click_mark", "mark_id": mid, "label": label, "x": gx, "y": gy, "button": button}

    def double_click_mark(self, mark_id: int) -> dict[str, Any]:
        mid = int(mark_id)
        if mid not in self._marks:
            raise ValueError(f"Unknown mark_id {mid}. Observe the screen first.")
        label, gx, gy = self._marks[mid]
        self.permissions.check_permission("computer", "double_click", {"mark_id": mid, "label": label, "x": gx, "y": gy})
        pag = _get_pyautogui()
        pag.doubleClick(x=gx, y=gy)
        return {"action": "double_click_mark", "mark_id": mid, "label": label, "x": gx, "y": gy}

    def type_into_mark(self, mark_id: int, text: str, press_enter: bool = False) -> dict[str, Any]:
        mid = int(mark_id)
        if mid not in self._marks:
            raise ValueError(f"Unknown mark_id {mid}. Observe the screen first.")
        label, gx, gy = self._marks[mid]
        self.permissions.check_permission("computer", "click", {"mark_id": mid, "label": label, "x": gx, "y": gy})
        self.permissions.check_permission("computer", "type_text", {"length": len(text)})
        pag = _get_pyautogui()
        pag.click(x=gx, y=gy)
        time.sleep(0.08)
        pag.write(text, interval=0.01)
        if press_enter:
            pag.press("enter")
        return {"action": "type_into_mark", "mark_id": mid, "label": label, "x": gx, "y": gy, "length": len(text), "enter": press_enter}

    def click_element_name(self, name: str) -> dict[str, Any]:
        target = name.strip().lower()
        if not target:
            raise ValueError("Element name cannot be empty.")
        match = next(((mid, info) for mid, info in self._marks.items() if info[0].strip().lower() == target), None)
        if not match:
            match = next(((mid, info) for mid, info in self._marks.items() if target in info[0].strip().lower()), None)
        if not match:
            raise ValueError(f"No visible UI element matching '{name}'. Observe screen again.")
        return self.click_mark(match[0])

    @property
    def last_screenshot_path(self) -> str:
        return self._last_screenshot_path

    def list_monitors(self) -> list[MonitorInfo]:
        return self.screen.list_monitors()

    def _ensure_observed(self, action_name: str) -> None:
        if not self.require_fresh_screenshot:
            return
        age = time.monotonic() - self._last_screenshot_ts
        if self._last_screenshot_ts == 0.0 or age > self.screenshot_max_age_sec:
            # Automatically capture before acting rather than clicking blindly
            logger.info("Capturing fresh screenshot before '%s' (no recent observation).", action_name)
            self.take_screenshot(monitor_index=self._active_monitor, save=True)

    # --- 1. Screenshots ---
    def take_screenshot(
        self,
        monitor_index: int = 1,
        region: tuple[int, int, int, int] | None = None,
        save: bool = True,
        max_width: int | None = None,
    ) -> dict[str, Any]:
        self.permissions.check_permission("computer", "take_screenshot", {"monitor_index": monitor_index})
        img, _, path, mon = self.screen.capture(
            monitor_index=monitor_index,
            region=region,
            save=save,
            max_width=max_width,
        )
        self._last_screenshot_ts = time.monotonic()
        self._last_screenshot_path = path
        self._last_monitor_size = (img.width, img.height)
        self._active_monitor = monitor_index
        active = self.windows.get_active_window()
        return {
            "screenshot_path": path,
            "width": img.width,
            "height": img.height,
            "monitor": mon.to_dict(),
            "active_window": active.title if active else "",
        }

    # --- 2-6. Mouse ---
    def click(
        self,
        x: int,
        y: int,
        *,
        button: str = "left",
        source_size: tuple[int, int] | None = None,
        monitor_index: int | None = None,
    ) -> dict[str, Any]:
        mon_idx = monitor_index if monitor_index is not None else self._active_monitor
        gx, gy = self.screen.scale_point(x, y, source_size=source_size, monitor_index=mon_idx)
        self.permissions.check_permission("computer", "click", {"x": gx, "y": gy, "button": button})
        self._ensure_observed("click")
        pag = _get_pyautogui()
        pag.click(x=gx, y=gy, button=button)
        return {"action": "click", "x": gx, "y": gy, "button": button}

    def double_click(
        self,
        x: int,
        y: int,
        *,
        source_size: tuple[int, int] | None = None,
        monitor_index: int | None = None,
    ) -> dict[str, Any]:
        mon_idx = monitor_index if monitor_index is not None else self._active_monitor
        gx, gy = self.screen.scale_point(x, y, source_size=source_size, monitor_index=mon_idx)
        self.permissions.check_permission("computer", "double_click", {"x": gx, "y": gy})
        self._ensure_observed("double_click")
        pag = _get_pyautogui()
        pag.doubleClick(x=gx, y=gy)
        return {"action": "double_click", "x": gx, "y": gy}

    def right_click(
        self,
        x: int,
        y: int,
        *,
        source_size: tuple[int, int] | None = None,
        monitor_index: int | None = None,
    ) -> dict[str, Any]:
        mon_idx = monitor_index if monitor_index is not None else self._active_monitor
        gx, gy = self.screen.scale_point(x, y, source_size=source_size, monitor_index=mon_idx)
        self.permissions.check_permission("computer", "right_click", {"x": gx, "y": gy})
        self._ensure_observed("right_click")
        pag = _get_pyautogui()
        pag.rightClick(x=gx, y=gy)
        return {"action": "right_click", "x": gx, "y": gy}

    def move_mouse(
        self,
        x: int,
        y: int,
        *,
        duration: float = 0.2,
        source_size: tuple[int, int] | None = None,
        monitor_index: int | None = None,
    ) -> dict[str, Any]:
        mon_idx = monitor_index if monitor_index is not None else self._active_monitor
        gx, gy = self.screen.scale_point(x, y, source_size=source_size, monitor_index=mon_idx)
        self.permissions.check_permission("computer", "move_mouse", {"x": gx, "y": gy})
        pag = _get_pyautogui()
        pag.moveTo(x=gx, y=gy, duration=max(0.0, duration))
        return {"action": "move_mouse", "x": gx, "y": gy}

    def scroll(self, direction: str = "down", amount: int = 5) -> dict[str, Any]:
        dir_low = direction.strip().lower()
        clicks = abs(int(amount)) * 120
        signed = -clicks if dir_low in ("down", "right") else clicks
        self.permissions.check_permission("computer", "scroll", {"direction": dir_low, "amount": amount})
        pag = _get_pyautogui()
        if dir_low in ("left", "right"):
            pag.hscroll(signed)
        else:
            pag.scroll(signed)
        return {"action": "scroll", "direction": dir_low, "amount": amount}

    # --- 7-9. Keyboard ---
    def type_text(self, text: str, interval: float = 0.01) -> dict[str, Any]:
        self.permissions.check_permission("computer", "type_text", {"length": len(text)})
        pag = _get_pyautogui()
        pag.write(text, interval=max(0.0, interval))
        return {"action": "type_text", "length": len(text)}

    def press_key(self, key: str) -> dict[str, Any]:
        k = key.strip().lower()
        self.permissions.check_permission("computer", "press_key", {"key": k})
        pag = _get_pyautogui()
        pag.press(k)
        return {"action": "press_key", "key": k}

    def hotkey(self, keys: list[str] | str) -> dict[str, Any]:
        if isinstance(keys, str):
            key_list = [part.strip().lower() for part in keys.replace("-", "+").split("+") if part.strip()]
        else:
            key_list = [str(k).strip().lower() for k in keys if str(k).strip()]
        if not key_list:
            raise ValueError("hotkey requires at least one key.")
        self.permissions.check_permission("computer", "hotkey", {"keys": key_list})
        pag = _get_pyautogui()
        pag.hotkey(*key_list)
        return {"action": "hotkey", "keys": key_list}

    # --- 10-14. Windows ---
    def get_active_window(self) -> dict[str, Any]:
        self.permissions.check_permission("computer", "get_active_window", {})
        info = self.windows.get_active_window()
        return info.to_dict() if info else {"title": "", "process_name": "", "hwnd": 0}

    def list_open_windows(self) -> list[dict[str, Any]]:
        self.permissions.check_permission("computer", "list_open_windows", {})
        return [w.to_dict() for w in self.windows.list_open_windows()]

    def switch_window(self, name: str) -> dict[str, Any]:
        self.permissions.check_permission("computer", "switch_window", {"name": name})
        ok, msg = self.windows.switch_window(name)
        return {"ok": ok, "message": msg}

    def launch_application(self, name: str) -> dict[str, Any]:
        self.permissions.check_permission(
            "computer",
            "launch_application",
            {"name": name},
            description=f"Launch desktop application '{name}'",
        )
        ok, msg = self.windows.launch_application(name)
        return {"ok": ok, "message": msg}

    def close_application(self, name: str) -> dict[str, Any]:
        self.permissions.check_permission(
            "computer",
            "close_application",
            {"name": name},
            description=f"Close desktop application '{name}' (unsaved work could be lost).",
        )
        ok, msg = self.windows.close_application(name)
        return {"ok": ok, "message": msg}
