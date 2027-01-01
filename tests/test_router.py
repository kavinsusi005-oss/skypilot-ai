"""Tests for the Mark-XXXIX-OR style smart intent router and quick actions."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.computer.quick_actions import QuickActions
from app.planner.router import route_message
from app.security.permissions import PermissionManager
from app.ui.hud_canvas import read_file_context


class _UnusedLLM:
    def active_provider(self) -> str:
        return "gemini"

    def is_configured(self) -> bool:
        return True

    async def chat(self, *args, **kwargs):
        raise AssertionError("Fast-path should NOT call the LLM")


@pytest.mark.asyncio
async def test_greeting_routes_to_instant_reply() -> None:
    res = await route_message(_UnusedLLM(), "hi")  # type: ignore[arg-type]
    assert res["mode"] == "reply"
    assert "skypilot" in res["reply"].lower()


@pytest.mark.asyncio
async def test_simple_commands_route_to_single_tool() -> None:
    r_app = await route_message(_UnusedLLM(), "open notepad")  # type: ignore[arg-type]
    assert r_app["mode"] == "tool" and r_app["tool"] == "open_app"
    assert r_app["args"]["app_name"] == "notepad"

    r_wa = await route_message(_UnusedLLM(), "open whatsapp")  # type: ignore[arg-type]
    assert r_wa["mode"] == "tool" and r_wa["tool"] == "open_app"
    assert r_wa["args"]["app_name"] == "whatsapp"

    r_wa_web = await route_message(_UnusedLLM(), "open whatsapp web")  # type: ignore[arg-type]
    assert r_wa_web["mode"] == "tool" and r_wa_web["tool"] == "open_website"

    r_site = await route_message(_UnusedLLM(), "open youtube")  # type: ignore[arg-type]
    assert r_site["mode"] == "tool" and r_site["tool"] == "open_website"

    r_yt = await route_message(_UnusedLLM(), "play lofi music on youtube")  # type: ignore[arg-type]
    assert r_yt["mode"] == "tool" and r_yt["tool"] == "youtube_play"

    r_vol = await route_message(_UnusedLLM(), "volume up")  # type: ignore[arg-type]
    assert r_vol["mode"] == "tool" and r_vol["tool"] == "volume_control"

    r_sys = await route_message(_UnusedLLM(), "system stats")  # type: ignore[arg-type]
    assert r_sys["mode"] == "tool" and r_sys["tool"] == "get_system_info"

    r_wx = await route_message(_UnusedLLM(), "weather in Chennai")  # type: ignore[arg-type]
    assert r_wx["mode"] == "tool" and r_wx["tool"] == "weather_report"
    assert r_wx["args"]["city"] == "Chennai"


def test_quick_actions_system_info_and_file_context(tmp_path: Path) -> None:
    qa = QuickActions(PermissionManager())
    info = qa.get_system_info()
    assert "cpu_percent" in info and "memory_percent" in info and "time" in info

    sample = tmp_path / "demo.py"
    sample.write_text("print('hello world')\n", encoding="utf-8")
    ctx = read_file_context(str(sample))
    assert "demo.py" in ctx and "print('hello world')" in ctx


def test_tts_detects_english_and_regional_scripts() -> None:
    from app.voice.tts import detect_language_code

    assert detect_language_code("Hello, how can I help you?") == "en-IN"
    assert detect_language_code("வணக்கம்! நான் எப்படி உதவட்டும்?") == "ta-IN"
    assert detect_language_code("नमस्ते! मैं आपकी कैसे मदद कर सकता हूँ?") == "hi-IN"
    assert detect_language_code("నమస్కారం! నేను మీకు ఎలా సహాయం చేయగలను?") == "te-IN"
    assert detect_language_code("നമസ്കാരം! എനിക്ക് എങ്ങനെ സഹായിക്കാം?") == "ml-IN"
    assert detect_language_code("ನಮಸ್ಕಾರ! ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಬಹುದು?") == "kn-IN"
    assert detect_language_code("Hello", preferred="ta-IN") == "ta-IN"
