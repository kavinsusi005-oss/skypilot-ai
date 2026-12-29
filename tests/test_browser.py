"""Tests for BrowserAgent URL validation, safety confirmations, and DOM-first actions."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.browser.agent import BrowserAgent
from app.security.permissions import PermissionDeniedError, PermissionManager
from app.security.workspace import WorkspaceGuard


def test_normalize_url_accepts_https_and_rejects_unsafe_schemes(tmp_path: Path) -> None:
    agent = BrowserAgent(PermissionManager(), WorkspaceGuard([tmp_path]))
    assert agent.normalize_url("example.com") == "https://example.com"
    assert agent.normalize_url("http://localhost:8000") == "http://localhost:8000"
    with pytest.raises(ValueError):
        agent.normalize_url("javascript:alert(1)")
    with pytest.raises(ValueError):
        agent.normalize_url("file:///C:/Windows/System32")


@pytest.mark.asyncio
async def test_submit_form_requires_confirmation(tmp_path: Path) -> None:
    perms = PermissionManager(require_confirmations=True, confirm_callback=lambda *_: False)
    agent = BrowserAgent(perms, WorkspaceGuard([tmp_path]))
    mock_page = MagicMock()
    mock_page.url = "https://example.com/checkout"
    mock_page.is_closed.return_value = False
    agent._browser = MagicMock()
    agent._page = mock_page

    with pytest.raises(PermissionDeniedError):
        await agent.submit_form("form#checkout")


@pytest.mark.asyncio
async def test_click_purchase_button_blocked_without_approval(tmp_path: Path) -> None:
    perms = PermissionManager(require_confirmations=True, confirm_callback=lambda *_: False)
    agent = BrowserAgent(perms, WorkspaceGuard([tmp_path]))
    mock_page = MagicMock()
    mock_page.url = "https://shop.example.com"
    mock_page.is_closed.return_value = False
    agent._browser = MagicMock()
    agent._page = mock_page

    with pytest.raises(PermissionDeniedError):
        await agent.click_element("Buy Now")


@pytest.mark.asyncio
async def test_open_url_and_extract_text_with_mock_page(tmp_path: Path) -> None:
    perms = PermissionManager(require_confirmations=True)
    agent = BrowserAgent(perms, WorkspaceGuard([tmp_path]))
    mock_resp = MagicMock(status=200)
    mock_locator = MagicMock()
    mock_locator.first.inner_text = AsyncMock(return_value="Hello Browser World")
    mock_page = MagicMock()
    mock_page.url = "https://example.com/"
    mock_page.is_closed.return_value = False
    mock_page.goto = AsyncMock(return_value=mock_resp)
    mock_page.title = AsyncMock(return_value="Example Domain")
    mock_page.locator = MagicMock(return_value=mock_locator)

    agent._browser = MagicMock()
    agent._page = mock_page

    opened = await agent.open_url("example.com")
    assert opened["status"] == 200
    assert opened["title"] == "Example Domain"

    extracted = await agent.extract_text("body")
    assert extracted["text"] == "Hello Browser World"
