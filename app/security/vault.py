"""Encrypted local credential store for API keys.

On Windows, the Fernet master key is additionally wrapped with Windows DPAPI
when pywin32 is available, binding decryption to the current Windows user account.
Environment variables take precedence only if explicitly requested or when no
vault entry exists.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger("skypilot.security.vault")

_DPAPI_PREFIX = b"DPAPI1:"


def _dpapi_protect(data: bytes) -> bytes | None:
    if sys.platform != "win32":
        return None
    try:
        import win32crypt  # type: ignore[import-untyped]

        return _DPAPI_PREFIX + win32crypt.CryptProtectData(data, "SKYPILOT AI Vault Key", None, None, None, 0)
    except Exception as exc:
        logger.debug("DPAPI protection unavailable, using raw key file: %s", exc)
        return None


def _dpapi_unprotect(raw: bytes) -> bytes:
    if raw.startswith(_DPAPI_PREFIX) and sys.platform == "win32":
        import win32crypt  # type: ignore[import-untyped]

        _, decrypted = win32crypt.CryptUnprotectData(raw[len(_DPAPI_PREFIX) :], None, None, None, 0)
        return decrypted
    return raw


class CredentialVault:
    """Thread-safe encrypted key-value store for sensitive API credentials."""

    def __init__(self, vault_path: Path | str, key_path: Path | str) -> None:
        self.vault_path = Path(vault_path)
        self.key_path = Path(key_path)
        self.vault_path.parent.mkdir(parents=True, exist_ok=True)
        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._fernet = Fernet(self._load_or_create_key())

    def _load_or_create_key(self) -> bytes:
        if self.key_path.exists():
            raw = self.key_path.read_bytes()
            return _dpapi_unprotect(raw).strip()

        key = Fernet.generate_key()
        protected = _dpapi_protect(key)
        self.key_path.write_bytes(protected if protected is not None else key)
        try:
            os.chmod(self.key_path, 0o600)
        except OSError:
            pass
        return key

    def _read_all(self) -> dict[str, str]:
        if not self.vault_path.exists():
            return {}
        try:
            ciphertext = self.vault_path.read_bytes()
            plaintext = self._fernet.decrypt(ciphertext)
            data = json.loads(plaintext.decode("utf-8"))
            return {str(k): str(v) for k, v in data.items()}
        except (InvalidToken, ValueError, OSError) as exc:
            logger.error("Failed to decrypt credential vault: %s", exc)
            return {}

    def _write_all(self, data: dict[str, str]) -> None:
        plaintext = json.dumps(data).encode("utf-8")
        ciphertext = self._fernet.encrypt(plaintext)
        self.vault_path.write_bytes(ciphertext)
        try:
            os.chmod(self.vault_path, 0o600)
        except OSError:
            pass

    def set_secret(self, name: str, value: str) -> None:
        with self._lock:
            data = self._read_all()
            if value.strip():
                data[name] = value.strip()
            else:
                data.pop(name, None)
            self._write_all(data)

    def get_secret(self, name: str, env_fallback: str | None = None) -> str:
        with self._lock:
            data = self._read_all()
            if name in data and data[name]:
                return data[name]
        if env_fallback:
            return os.getenv(env_fallback, "").strip()
        return os.getenv(name, "").strip()

    def delete_secret(self, name: str) -> None:
        with self._lock:
            data = self._read_all()
            if name in data:
                data.pop(name, None)
                self._write_all(data)

    def has_secret(self, name: str, env_fallback: str | None = None) -> bool:
        return bool(self.get_secret(name, env_fallback=env_fallback))

    def list_keys(self) -> list[str]:
        with self._lock:
            return sorted(self._read_all().keys())

    @staticmethod
    def mask(value: str) -> str:
        if not value:
            return ""
        if len(value) <= 8:
            return "•" * len(value)
        return f"{value[:4]}••••••••{value[-4:]}"
