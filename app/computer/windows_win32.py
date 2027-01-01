"""Windows 11 window & application integration powered by PyWin32 and psutil."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Any

import psutil

logger = logging.getLogger("skypilot.computer.win32")

APP_ALIASES: dict[str, list[str]] = {
    "vscode": ["code", "code.cmd"],
    "vs code": ["code", "code.cmd"],
    "visual studio code": ["code", "code.cmd"],
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "calc": ["calc.exe"],
    "paint": ["mspaint.exe"],
    "explorer": ["explorer.exe"],
    "file explorer": ["explorer.exe"],
    "cmd": ["cmd.exe"],
    "terminal": ["wt.exe", "powershell.exe"],
    "windows terminal": ["wt.exe", "powershell.exe"],
    "powershell": ["powershell.exe"],
    "chrome": ["chrome.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"],
    "google chrome": ["chrome.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"],
    "edge": ["msedge.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"],
    "microsoft edge": ["msedge.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"],
    "settings": ["ms-settings:"],
    "task manager": ["taskmgr.exe"],
    "whatsapp": ["whatsapp:", r"shell:AppsFolder\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"],
    "whatsapp desktop": ["whatsapp:", r"shell:AppsFolder\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"],
    "store": ["ms-windows-store:"],
    "microsoft store": ["ms-windows-store:"],
    "photos": ["ms-photos:"],
    "clock": ["ms-clock:"],
}


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    pid: int = 0
    process_name: str = ""
    left: int = 0
    top: int = 0
    right: int = 0
    bottom: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "hwnd": self.hwnd,
            "title": self.title,
            "pid": self.pid,
            "process_name": self.process_name,
            "rect": [self.left, self.top, self.right, self.bottom],
        }


def _safe_process_name(pid: int) -> str:
    if pid <= 0:
        return ""
    try:
        return psutil.Process(pid).name()
    except (psutil.Error, OSError):
        return ""


class WindowsManager:
    """Inspects, switches, launches, and closes Windows desktop applications."""

    def get_active_window(self) -> WindowInfo | None:
        if sys.platform != "win32":
            return None
        try:
            import win32gui  # type: ignore[import-untyped]
            import win32process  # type: ignore[import-untyped]

            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                return None
            title = win32gui.GetWindowText(hwnd) or ""
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            return WindowInfo(
                hwnd=int(hwnd),
                title=title,
                pid=int(pid),
                process_name=_safe_process_name(int(pid)),
                left=int(left),
                top=int(top),
                right=int(right),
                bottom=int(bottom),
            )
        except Exception as exc:
            logger.warning("get_active_window failed: %s", exc)
            return None

    def list_open_windows(self) -> list[WindowInfo]:
        if sys.platform != "win32":
            return []
        try:
            import win32gui  # type: ignore[import-untyped]
            import win32process  # type: ignore[import-untyped]

            windows: list[WindowInfo] = []

            def _enum_cb(hwnd: int, _: Any) -> bool:
                if not win32gui.IsWindowVisible(hwnd):
                    return True
                title = (win32gui.GetWindowText(hwnd) or "").strip()
                if not title:
                    return True
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                try:
                    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                except Exception:
                    left = top = right = bottom = 0
                windows.append(
                    WindowInfo(
                        hwnd=int(hwnd),
                        title=title,
                        pid=int(pid),
                        process_name=_safe_process_name(int(pid)),
                        left=int(left),
                        top=int(top),
                        right=int(right),
                        bottom=int(bottom),
                    )
                )
                return True

            win32gui.EnumWindows(_enum_cb, None)
            return windows
        except Exception as exc:
            logger.warning("list_open_windows failed: %s", exc)
            return []

    def switch_window(self, name: str) -> tuple[bool, str]:
        target = name.strip().lower()
        if not target:
            return False, "Window name cannot be empty."
        if sys.platform != "win32":
            return False, "Window switching is only supported on Windows."

        windows = self.list_open_windows()
        match = next(
            (w for w in windows if target in w.title.lower() or target in w.process_name.lower()),
            None,
        )
        if not match:
            return False, f"No open window matching '{name}' was found."

        try:
            import win32con  # type: ignore[import-untyped]
            import win32gui  # type: ignore[import-untyped]

            hwnd = match.hwnd
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(hwnd)
            return True, f"Switched to window '{match.title}' ({match.process_name})."
        except Exception as exc:
            return False, f"Failed to focus window '{match.title}': {exc}"

    def _find_start_app_id(self, name: str) -> str | None:
        """Look up an installed Windows Store / UWP / Start Menu app ID via Get-StartApps."""
        if sys.platform != "win32":
            return None
        target = name.strip().lower().replace("'", "")
        if not target:
            return None
        script = (
            "$apps = Get-StartApps -ErrorAction SilentlyContinue; "
            f"$m = $apps | Where-Object {{ $_.Name.ToLower() -eq '{target}' }} | Select-Object -First 1; "
            f"if (-not $m) {{ $m = $apps | Where-Object {{ $_.Name.ToLower() -like '*{target}*' }} | Select-Object -First 1 }}; "
            "if ($m) { Write-Output $m.AppID }"
        )
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True,
                text=True,
                timeout=6.0,
                creationflags=creationflags,
            )
            app_id = (proc.stdout or "").strip().splitlines()
            if app_id and app_id[0].strip():
                return app_id[0].strip()
        except Exception as exc:
            logger.debug("Get-StartApps lookup failed for '%s': %s", name, exc)
        return None

    def launch_application(self, name: str) -> tuple[bool, str]:
        raw = name.strip()
        if not raw:
            return False, "Application name cannot be empty."

        candidates = list(APP_ALIASES.get(raw.lower(), []))
        last_error = ""

        # 1. Check direct alias candidates (URIs, shell:AppsFolder, known exes)
        for cand in candidates:
            try:
                if cand.startswith("shell:") and sys.platform == "win32":
                    subprocess.Popen(["explorer.exe", cand], close_fds=True)
                    return True, f"Launched '{raw}' ({cand})."

                if cand.endswith(":") and " " not in cand and sys.platform == "win32":
                    os.startfile(cand)  # type: ignore[attr-defined]
                    return True, f"Launched '{raw}' ({cand})."

                resolved = shutil.which(cand) or (cand if os.path.exists(cand) else None)
                if resolved:
                    subprocess.Popen([resolved], close_fds=True)
                    return True, f"Launched '{raw}' ({resolved})."
            except Exception as exc:
                last_error = str(exc)
                continue

        # 2. Check dynamic Windows Start Menu / Store AppID (supports ANY installed MSIX/UWP app!)
        if sys.platform == "win32":
            app_id = self._find_start_app_id(raw)
            if app_id:
                try:
                    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"], close_fds=True)
                    return True, f"Launched installed Windows app '{raw}' ({app_id})."
                except Exception as exc:
                    last_error = str(exc)

        # 3. Direct executable lookup in PATH / filesystem
        for cand in [raw]:
            try:
                resolved = shutil.which(cand) or (cand if os.path.exists(cand) else None)
                if resolved:
                    subprocess.Popen([resolved], close_fds=True)
                    return True, f"Launched '{raw}' ({resolved})."
                if sys.platform == "win32":
                    subprocess.Popen(["cmd", "/c", "start", "", cand], shell=False)
                    return True, f"Requested Windows launch for '{raw}' ({cand})."
            except Exception as exc:
                last_error = str(exc)

        return False, f"Could not launch application '{raw}': {last_error or 'not found'}"

    def close_application(self, name: str) -> tuple[bool, str]:
        target = name.strip().lower()
        if not target:
            return False, "Application name cannot be empty."

        closed: list[str] = []
        # First try graceful WM_CLOSE on matching windows
        if sys.platform == "win32":
            try:
                import win32con  # type: ignore[import-untyped]
                import win32gui  # type: ignore[import-untyped]

                for win in self.list_open_windows():
                    if target in win.title.lower() or target in win.process_name.lower():
                        win32gui.PostMessage(win.hwnd, win32con.WM_CLOSE, 0, 0)
                        closed.append(win.title)
            except Exception as exc:
                logger.debug("WM_CLOSE attempt error: %s", exc)

        if closed:
            return True, f"Sent close signal to window(s): {', '.join(closed[:5])}"

        # Fallback: terminate matching user processes by name
        terminated: list[str] = []
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pname = (proc.info.get("name") or "").lower()
                if target in pname and pname not in ("explorer.exe", "csrss.exe", "winlogon.exe", "services.exe"):
                    proc.terminate()
                    terminated.append(f"{proc.info['name']}({proc.info['pid']})")
            except (psutil.Error, OSError):
                continue

        if terminated:
            return True, f"Terminated process(es): {', '.join(terminated[:5])}"
        return False, f"No matching window or process found for '{name}'."
