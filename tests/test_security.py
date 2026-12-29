"""Tests for security controls: CredentialVault, WorkspaceGuard, PermissionManager, AuditLogger."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.coding.agent import CodingAgent
from app.database.db import Database
from app.security.audit import AuditLogger
from app.security.permissions import PermissionDeniedError, PermissionManager, RiskLevel
from app.security.vault import CredentialVault
from app.security.workspace import WorkspaceGuard, WorkspaceViolationError


def test_credential_vault_encrypts_and_masks(tmp_path: Path) -> None:
    vault = CredentialVault(tmp_path / "creds.vault", tmp_path / ".vault.key")
    secret = "sk-test-1234567890abcdef"
    vault.set_secret("OPENAI_API_KEY", secret)

    raw_bytes = (tmp_path / "creds.vault").read_bytes()
    assert secret.encode("utf-8") not in raw_bytes
    assert vault.get_secret("OPENAI_API_KEY") == secret
    assert vault.mask(secret) == "sk-t••••••••cdef"

    vault.delete_secret("OPENAI_API_KEY")
    assert vault.get_secret("OPENAI_API_KEY") == ""


def test_workspace_guard_blocks_path_traversal(tmp_path: Path) -> None:
    ws_root = tmp_path / "approved"
    ws_root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")

    guard = WorkspaceGuard([ws_root])
    assert guard.is_allowed(ws_root / "ok.py")
    assert not guard.is_allowed(outside)
    with pytest.raises(WorkspaceViolationError):
        guard.resolve_safe("../outside.txt")


def test_coding_agent_prevents_reading_outside_workspace(tmp_path: Path) -> None:
    ws_root = tmp_path / "ws"
    ws_root.mkdir()
    guard = WorkspaceGuard([ws_root])
    agent = CodingAgent(workspace=guard, permissions=PermissionManager())
    with pytest.raises(WorkspaceViolationError):
        agent.read_file(str(tmp_path / "forbidden.txt"))


def test_permission_manager_blocks_critical_and_confirms_high(tmp_path: Path) -> None:
    db = Database(tmp_path / "audit.db")
    audit = AuditLogger(db)
    perms = PermissionManager(audit=audit, require_confirmations=True, confirm_callback=lambda *_: False)

    assert perms.assess_command("format C:") == RiskLevel.CRITICAL
    with pytest.raises(PermissionDeniedError):
        perms.check_permission("coding", "run_command", {"command": "format C:"})

    with pytest.raises(PermissionDeniedError):
        perms.check_permission("coding", "delete_file", {"path": "a.py"})

    # Now approve confirmation callback
    perms.set_confirm_callback(lambda *_: True)
    perms.check_permission("coding", "delete_file", {"path": "a.py"})

    logs = audit.recent(limit=10)
    assert any(l["decision"] == "blocked_policy" for l in logs)
    assert any(l["decision"] == "denied_by_user" for l in logs)
    assert any(l["decision"] == "allowed" for l in logs)


def test_emergency_stop_halts_all_actions() -> None:
    perms = PermissionManager()
    perms.trigger_emergency_stop()
    assert perms.is_stopped
    with pytest.raises(PermissionDeniedError):
        perms.check_permission("computer", "click", {"x": 10, "y": 10})
    perms.reset_emergency_stop()
    assert not perms.is_stopped


def test_audit_logger_redacts_secrets(tmp_path: Path) -> None:
    db = Database(tmp_path / "audit.db")
    audit = AuditLogger(db)
    audit.log("config", "save_key", "low", "allowed", {"api_key": "sk-super-secret", "provider": "openai"})
    entry = audit.recent(limit=1)[0]
    assert entry["details"]["api_key"] == "***REDACTED***"
    assert entry["details"]["provider"] == "openai"
