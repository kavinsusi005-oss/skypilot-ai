"""Centralized settings management using Pydantic and environment variables."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = DATA_DIR / "logs"
SCREENSHOTS_DIR = DATA_DIR / "screenshots"
DEFAULT_WORKSPACE = BASE_DIR / "workspace"

ProviderName = Literal["openai", "gemini", "anthropic", "openrouter", "ollama", "custom"]

DEFAULT_MODELS: dict[str, list[str]] = {
    "gemini": ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-flash-latest", "gemini-3.1-flash-lite", "gemini-flash-lite-latest"],
    "openrouter": [
        "google/gemma-4-31b-it:free",
        "google/gemma-4-26b-a4b-it:free",
        "nvidia/nemotron-3.5-super-vl:free",
        "nvidia/nemotron-3.5-lightning:free",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
        "scaledown/toolcall:free",
    ],
    "openai": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1"],
    "anthropic": ["claude-sonnet-4-20250514", "claude-3-5-sonnet-latest", "claude-3-5-haiku-latest"],
    "ollama": ["llama3.2-vision", "qwen2.5-vl", "llava", "llama3.2:latest", "llama3.2"],
    "custom": ["default"],
}

load_dotenv(BASE_DIR / ".env", override=False)


def _split_paths(raw: str) -> list[str]:
    if not raw.strip():
        return [str(DEFAULT_WORKSPACE)]
    sep = ";" if os.name == "nt" else ":"
    parts = [p.strip() for p in raw.split(sep) if p.strip()]
    return parts or [str(DEFAULT_WORKSPACE)]


class AppSettings(BaseModel):
    """Runtime settings loaded from environment variables and defaults."""

    app_name: str = "SKYPILOT AI"
    version: str = "1.0.0"

    provider: ProviderName = Field(
        default_factory=lambda: _valid_provider(os.getenv("SKYPILOT_PROVIDER", "openai"))
    )
    model: str = Field(default_factory=lambda: os.getenv("SKYPILOT_MODEL", "gpt-4o-mini"))

    ollama_base_url: str = Field(
        default_factory=lambda: os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    )
    custom_api_base_url: str = Field(
        default_factory=lambda: os.getenv("CUSTOM_API_BASE_URL", "")
    )

    wake_word: str = Field(default_factory=lambda: os.getenv("WAKE_WORD", "hey skypilot"))
    wake_word_enabled: bool = Field(
        default_factory=lambda: os.getenv("WAKE_WORD_ENABLED", "false").lower() == "true"
    )

    allowed_workspaces: list[str] = Field(
        default_factory=lambda: _split_paths(os.getenv("SKYPILOT_ALLOWED_WORKSPACES", ""))
    )
    require_confirmations: bool = Field(
        default_factory=lambda: os.getenv("SKYPILOT_REQUIRE_CONFIRMATIONS", "true").lower() == "true"
    )
    screenshot_interval_sec: float = Field(
        default_factory=lambda: float(os.getenv("SKYPILOT_SCREENSHOT_INTERVAL_SEC", "1.0")),
        ge=0.2,
        le=30.0,
    )
    max_steps: int = Field(
        default_factory=lambda: int(os.getenv("SKYPILOT_MAX_STEPS", "20")),
        ge=1,
        le=100,
    )

    api_host: str = Field(default_factory=lambda: os.getenv("SKYPILOT_API_HOST", "127.0.0.1"))
    api_port: int = Field(default_factory=lambda: int(os.getenv("SKYPILOT_API_PORT", "8765")))
    api_enabled: bool = Field(
        default_factory=lambda: os.getenv("SKYPILOT_API_ENABLED", "false").lower() == "true"
    )

    tesseract_cmd: str = Field(default_factory=lambda: os.getenv("TESSERACT_CMD", ""))
    log_level: str = Field(default_factory=lambda: os.getenv("SKYPILOT_LOG_LEVEL", "INFO"))

    db_path: Path = Field(default_factory=lambda: DATA_DIR / "skypilot.db")
    vault_path: Path = Field(default_factory=lambda: DATA_DIR / "credentials.vault")
    vault_key_path: Path = Field(default_factory=lambda: DATA_DIR / ".vault.key")
    logs_dir: Path = Field(default_factory=lambda: LOGS_DIR)
    screenshots_dir: Path = Field(default_factory=lambda: SCREENSHOTS_DIR)

    def ensure_dirs(self) -> None:
        """Create required runtime directories if missing."""
        for path in (DATA_DIR, self.logs_dir, self.screenshots_dir, DEFAULT_WORKSPACE):
            path.mkdir(parents=True, exist_ok=True)
        for ws in self.allowed_workspaces:
            try:
                Path(ws).mkdir(parents=True, exist_ok=True)
            except OSError:
                pass


def _valid_provider(value: str) -> ProviderName:
    v = value.strip().lower()
    if v in ("openai", "gemini", "anthropic", "openrouter", "ollama", "custom"):
        return v  # type: ignore[return-value]
    return "gemini"


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Return cached application settings instance."""
    settings = AppSettings()
    settings.ensure_dirs()
    return settings


def save_env_override(updates: dict[str, str], env_path: Path | None = None) -> None:
    """Persist non-secret configuration changes into the local .env file."""
    target = env_path or (BASE_DIR / ".env")
    existing: dict[str, str] = {}
    lines: list[str] = []
    if target.exists():
        lines = target.read_text(encoding="utf-8").splitlines()
        for line in lines:
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                k, _, v = stripped.partition("=")
                existing[k.strip()] = v

    existing.update(updates)
    for k, v in updates.items():
        os.environ[k] = v

    rendered: list[str] = []
    written: set[str] = set()
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k, _, _ = stripped.partition("=")
            key = k.strip()
            if key in updates:
                rendered.append(f"{key}={updates[key]}")
                written.add(key)
                continue
        rendered.append(line)

    for key, val in updates.items():
        if key not in written:
            rendered.append(f"{key}={val}")

    target.write_text("\n".join(rendered) + "\n", encoding="utf-8")
    get_settings.cache_clear()
