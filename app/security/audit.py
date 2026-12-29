"""Audit logger persisting security and tool decisions."""

from __future__ import annotations

import logging
from typing import Any

from app.database.db import Database

logger = logging.getLogger("skypilot.audit")


class AuditLogger:
    """Records agent actions, permission decisions, and security events."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def log(
        self,
        category: str,
        action: str,
        risk_level: str,
        decision: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        clean_details = _redact_secrets(details or {})
        self.db.add_audit_log(category, action, risk_level, decision, clean_details)
        logger.info(
            "AUDIT [%s] %s risk=%s decision=%s",
            category,
            action,
            risk_level,
            decision,
            extra={"extra_data": clean_details},
        )

    def recent(self, limit: int = 200) -> list[dict[str, Any]]:
        return self.db.list_audit_logs(limit=limit)


_SENSITIVE_KEYS = {"api_key", "key", "token", "password", "secret", "authorization", "credential"}


def _redact_secrets(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in data.items():
        if any(s in k.lower() for s in _SENSITIVE_KEYS):
            out[k] = "***REDACTED***"
        elif isinstance(v, dict):
            out[k] = _redact_secrets(v)
        else:
            text = str(v)
            out[k] = text if len(text) <= 500 else text[:500] + "…"
    return out
