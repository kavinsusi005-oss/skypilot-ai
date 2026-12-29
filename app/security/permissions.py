"""Permission management, risk classification, confirmations, and emergency stop."""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from enum import Enum
from typing import Any

from app.security.audit import AuditLogger


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class PermissionDeniedError(PermissionError):
    """Raised when an action is denied by policy, user, or emergency stop."""


ConfirmCallback = Callable[[str, str, RiskLevel, dict[str, Any]], bool]

# Commands that should never run automatically (destructive system ops, privilege escalation, etc.)
_BLOCKED_COMMAND_PATTERNS = [
    r"\brm\s+-rf\s+/\s*$",
    r"\bformat\s+[a-z]:",
    r"\bdiskpart\b",
    r"\bbcdedit\b",
    r"\breg\s+delete\s+hklm",
    r"\bshutdown\s+/[sr]",
    r"\bcipher\s+/w",
]

_CONFIRM_COMMAND_PATTERNS = [
    r"\bpip\s+install\b",
    r"\bnpm\s+install\b",
    r"\bwinget\s+install\b",
    r"\bchoco\s+install\b",
    r"\bdel\s+",
    r"\bremove-item\b",
    r"\brmdir\b",
    r"\brm\s+",
    r"\bgit\s+push\b",
    r"\bcurl\b.*\|\s*(sh|bash|powershell|iex)",
    r"\binvoke-expression\b|\biex\b",
]

_HIGH_RISK_TOOLS = {
    "delete_file",
    "close_application",
    "submit_form",
    "send_email",
    "purchase",
    "publish_content",
    "install_package",
    "run_command",
}

_COMPUTER_CONTROL_TOOLS = {
    "click",
    "double_click",
    "right_click",
    "move_mouse",
    "scroll",
    "type_text",
    "press_key",
    "hotkey",
    "switch_window",
    "launch_application",
    "close_application",
}

_SENSITIVE_ACTION_KEYWORDS = (
    "password",
    "mfa",
    "2fa",
    "otp",
    "credit card",
    "cvv",
    "bank account",
    "bypass",
    "disable defender",
    "disable firewall",
)


class PermissionManager:
    """Central policy gate for all autonomous desktop, browser, and coding actions."""

    def __init__(
        self,
        audit: AuditLogger | None = None,
        *,
        require_confirmations: bool = True,
        computer_control_enabled: bool = True,
        confirm_callback: ConfirmCallback | None = None,
    ) -> None:
        self.audit = audit
        self.require_confirmations = require_confirmations
        self.computer_control_enabled = computer_control_enabled
        self._confirm_callback = confirm_callback
        self._emergency_stop = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()  # set == not paused

    def set_confirm_callback(self, callback: ConfirmCallback | None) -> None:
        self._confirm_callback = callback

    # --- Emergency stop & pause ---
    def trigger_emergency_stop(self) -> None:
        self._emergency_stop.set()
        self._pause_event.set()  # unblock waiting loops so they exit promptly
        if self.audit:
            self.audit.log("security", "emergency_stop", RiskLevel.CRITICAL.value, "triggered")

    def reset_emergency_stop(self) -> None:
        self._emergency_stop.clear()
        self._pause_event.set()
        if self.audit:
            self.audit.log("security", "emergency_stop_reset", RiskLevel.MEDIUM.value, "reset")

    @property
    def is_stopped(self) -> bool:
        return self._emergency_stop.is_set()

    def pause(self) -> None:
        self._pause_event.clear()

    def resume(self) -> None:
        self._pause_event.set()

    @property
    def is_paused(self) -> bool:
        return not self._pause_event.is_set()

    def wait_if_paused(self) -> None:
        while not self._pause_event.wait(timeout=0.1):
            if self._emergency_stop.is_set():
                raise PermissionDeniedError("Emergency STOP is active.")
        if self._emergency_stop.is_set():
            raise PermissionDeniedError("Emergency STOP is active.")

    def revoke_computer_control(self) -> None:
        self.computer_control_enabled = False
        if self.audit:
            self.audit.log("security", "computer_control_revoked", RiskLevel.HIGH.value, "revoked")

    def grant_computer_control(self) -> None:
        self.computer_control_enabled = True
        if self.audit:
            self.audit.log("security", "computer_control_granted", RiskLevel.MEDIUM.value, "granted")

    def assess_command(self, command: str) -> RiskLevel:
        low = command.lower().strip()
        for pat in _BLOCKED_COMMAND_PATTERNS:
            if re.search(pat, low):
                return RiskLevel.CRITICAL
        for pat in _CONFIRM_COMMAND_PATTERNS:
            if re.search(pat, low):
                return RiskLevel.HIGH
        for kw in _SENSITIVE_ACTION_KEYWORDS:
            if kw in low:
                return RiskLevel.CRITICAL
        return RiskLevel.MEDIUM

    def assess_action(self, tool_name: str, args: dict[str, Any]) -> RiskLevel:
        if tool_name == "run_command":
            return self.assess_command(str(args.get("command", "")))
        if tool_name in ("take_screenshot", "get_active_window", "list_open_windows", "read_file", "list_dir", "extract_text"):
            return RiskLevel.LOW
        if tool_name in _HIGH_RISK_TOOLS:
            return RiskLevel.HIGH
        combined = " ".join(str(v) for v in args.values()).lower()
        for kw in ("purchase", "checkout", "pay ", "send email", "delete ", "format "):
            if kw in combined:
                return RiskLevel.HIGH
        for kw in ("bypass mfa", "bypass password", "crack password", "disable firewall"):
            if kw in combined:
                return RiskLevel.CRITICAL
        return RiskLevel.MEDIUM

    def check_permission(
        self,
        category: str,
        tool_name: str,
        args: dict[str, Any] | None = None,
        *,
        description: str = "",
    ) -> None:
        payload = args or {}
        if self._emergency_stop.is_set():
            if self.audit:
                self.audit.log(category, tool_name, RiskLevel.CRITICAL.value, "blocked_emergency_stop", payload)
            raise PermissionDeniedError("Action blocked: Emergency STOP is active.")

        if tool_name in _COMPUTER_CONTROL_TOOLS and not self.computer_control_enabled:
            if self.audit:
                self.audit.log(category, tool_name, RiskLevel.HIGH.value, "blocked_revoked", payload)
            raise PermissionDeniedError("Computer-control permission has been revoked by the user.")

        risk = self.assess_action(tool_name, payload)

        if risk == RiskLevel.CRITICAL:
            if self.audit:
                self.audit.log(category, tool_name, risk.value, "blocked_policy", payload)
            raise PermissionDeniedError(
                f"Blocked critical/unsafe action '{tool_name}'. SKYPILOT AI will not bypass access controls or run destructive system commands."
            )

        if risk == RiskLevel.HIGH and self.require_confirmations:
            approved = False
            if self._confirm_callback is not None:
                approved = bool(
                    self._confirm_callback(
                        tool_name,
                        description or f"Allow '{tool_name}' with arguments: {payload}",
                        risk,
                        payload,
                    )
                )
            if not approved:
                if self.audit:
                    self.audit.log(category, tool_name, risk.value, "denied_by_user", payload)
                raise PermissionDeniedError(
                    f"Action '{tool_name}' requires explicit user confirmation and was denied."
                )

        if self.audit:
            self.audit.log(category, tool_name, risk.value, "allowed", payload)
