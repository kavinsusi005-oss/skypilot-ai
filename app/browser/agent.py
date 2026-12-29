"""Production Playwright browser agent prioritizing DOM accessibility over raw coordinates."""

from __future__ import annotations

import logging
import time
import urllib.parse
from pathlib import Path
from typing import Any

from app.security.permissions import PermissionManager
from app.security.workspace import WorkspaceGuard

logger = logging.getLogger("skypilot.browser")


class BrowserNotReadyError(RuntimeError):
    """Raised when Playwright or its Chromium binary is unavailable."""


class BrowserAgent:
    """Async Playwright browser controller with multi-tab support, DOM snapshot, and safety gates."""

    def __init__(
        self,
        permissions: PermissionManager,
        workspace: WorkspaceGuard,
        screenshots_dir: Path | None = None,
        *,
        headless: bool = False,
    ) -> None:
        self.permissions = permissions
        self.workspace = workspace
        self.screenshots_dir = screenshots_dir
        self.headless = headless
        self._playwright: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._page: Any = None
        self._console_errors: list[str] = []
        self._page_errors: list[str] = []

    @property
    def is_running(self) -> bool:
        return self._browser is not None and self._page is not None

    async def start(self) -> None:
        if self.is_running:
            return
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise BrowserNotReadyError(
                "Playwright is not installed. Run: pip install playwright && playwright install chromium"
            ) from exc

        try:
            self._playwright = await async_playwright().start()
            launch_errors: list[str] = []
            for label, kwargs in (
                ("chromium", {"headless": self.headless}),
                ("chrome", {"channel": "chrome", "headless": self.headless}),
                ("msedge", {"channel": "msedge", "headless": self.headless}),
            ):
                try:
                    self._browser = await self._playwright.chromium.launch(**kwargs)
                    logger.info("Playwright browser launched using %s.", label)
                    break
                except Exception as exc:
                    launch_errors.append(f"{label}: {exc}")
            if self._browser is None:
                raise RuntimeError(" | ".join(launch_errors))

            downloads_dir = self.workspace.primary_root() / "downloads"
            downloads_dir.mkdir(parents=True, exist_ok=True)
            self._context = await self._browser.new_context(
                accept_downloads=True,
                viewport={"width": 1280, "height": 800},
            )
            self._page = await self._context.new_page()
            self._attach_listeners(self._page)
        except Exception as exc:
            await self.close()
            raise BrowserNotReadyError(
                f"Failed to launch Chromium/Chrome/Edge via Playwright: {exc}. "
                "Install Chrome/Edge or run: python -m playwright install chromium"
            ) from exc

    def _attach_listeners(self, page: Any) -> None:
        def _on_console(msg: Any) -> None:
            if msg.type == "error":
                self._console_errors.append(str(msg.text))
                self._console_errors = self._console_errors[-50:]

        def _on_page_error(err: Any) -> None:
            self._page_errors.append(str(err))
            self._page_errors = self._page_errors[-50:]

        page.on("console", _on_console)
        page.on("pageerror", _on_page_error)

    async def close(self) -> None:
        for obj in (self._context, self._browser):
            if obj is not None:
                try:
                    await obj.close()
                except Exception:
                    pass
        if self._playwright is not None:
            try:
                await self._playwright.stop()
            except Exception:
                pass
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None

    async def _require_page(self) -> Any:
        await self.start()
        if self._page is None or self._page.is_closed():
            self._page = await self._context.new_page()
            self._attach_listeners(self._page)
        return self._page

    @staticmethod
    def normalize_url(url: str) -> str:
        import re

        raw = url.strip()
        if not raw:
            raise ValueError("URL cannot be empty.")
        if "://" not in raw:
            scheme_match = re.match(r"^([a-zA-Z][a-zA-Z0-9+.-]*):(.*)$", raw)
            if scheme_match and not scheme_match.group(2).split("/", 1)[0].isdigit():
                raise ValueError(f"Unsupported URL scheme: '{scheme_match.group(1)}'. Only http/https are allowed.")
            raw = f"https://{raw}"
        parsed = urllib.parse.urlparse(raw)
        if parsed.scheme not in ("http", "https"):
            raise ValueError(f"Unsupported URL scheme: '{parsed.scheme}'. Only http/https are allowed.")
        return raw

    async def open_url(self, url: str) -> dict[str, Any]:
        target = self.normalize_url(url)
        self.permissions.check_permission("browser", "open_url", {"url": target})
        page = await self._require_page()
        resp = await page.goto(target, wait_until="domcontentloaded", timeout=30000)
        title = await page.title()
        return {
            "url": page.url,
            "title": title,
            "status": resp.status if resp else None,
        }

    async def search_web(self, query: str) -> dict[str, Any]:
        q = query.strip()
        if not q:
            raise ValueError("Search query cannot be empty.")
        encoded = urllib.parse.quote_plus(q)
        url = f"https://duckduckgo.com/?q={encoded}"
        result = await self.open_url(url)
        result["query"] = q
        return result

    async def navigate(self, action: str) -> dict[str, Any]:
        page = await self._require_page()
        act = action.strip().lower()
        self.permissions.check_permission("browser", "navigate", {"action": act})
        if act == "back":
            await page.go_back(wait_until="domcontentloaded")
        elif act == "forward":
            await page.go_forward(wait_until="domcontentloaded")
        elif act == "reload":
            await page.reload(wait_until="domcontentloaded")
        else:
            raise ValueError("navigate action must be one of: back, forward, reload.")
        return {"url": page.url, "title": await page.title()}

    async def get_accessibility_snapshot(self, max_elements: int = 50) -> list[dict[str, Any]]:
        """Extract structured DOM accessibility metadata for buttons, links, and form fields."""
        page = await self._require_page()
        js = """(limit) => {
            const items = [];
            const nodes = document.querySelectorAll('a, button, input, select, textarea, [role="button"], [role="link"], [role="textbox"]');
            for (const el of nodes) {
                const rect = el.getBoundingClientRect();
                if (rect.width === 0 && rect.height === 0) continue;
                const tag = el.tagName.toLowerCase();
                const role = el.getAttribute('role') || (tag === 'a' ? 'link' : tag === 'button' ? 'button' : tag);
                const label = (
                    el.getAttribute('aria-label') ||
                    el.innerText ||
                    el.getAttribute('placeholder') ||
                    el.getAttribute('name') ||
                    el.getAttribute('title') ||
                    ''
                ).trim().slice(0, 100);
                items.push({
                    tag,
                    role,
                    type: el.getAttribute('type') || '',
                    label,
                    id: el.id || '',
                    name: el.getAttribute('name') || '',
                    href: tag === 'a' ? (el.getAttribute('href') || '') : '',
                    x: Math.round(rect.left + rect.width / 2),
                    y: Math.round(rect.top + rect.height / 2),
                });
                if (items.length >= limit) break;
            }
            return items;
        }"""
        return await page.evaluate(js, max_elements)

    async def click_element(self, target: str) -> dict[str, Any]:
        """Click an element by CSS selector, accessible role/text, or visible text."""
        self.permissions.check_permission("browser", "click_element", {"target": target})
        page = await self._require_page()
        low = target.lower()
        if any(kw in low for kw in ("buy now", "place order", "purchase", "checkout", "pay now", "send email")):
            self.permissions.check_permission(
                "browser",
                "purchase",
                {"target": target},
                description=f"Click sensitive action '{target}' on {page.url}",
            )
        # Prefer semantic text/role locators before raw CSS
        try:
            locator = page.get_by_role("button", name=target, exact=False).first
            if await locator.count() > 0:
                await locator.click(timeout=5000)
                return {"clicked": target, "strategy": "role:button", "url": page.url}
        except Exception:
            pass
        try:
            locator = page.get_by_role("link", name=target, exact=False).first
            if await locator.count() > 0:
                await locator.click(timeout=5000)
                return {"clicked": target, "strategy": "role:link", "url": page.url}
        except Exception:
            pass
        try:
            locator = page.get_by_text(target, exact=False).first
            if await locator.count() > 0:
                await locator.click(timeout=5000)
                return {"clicked": target, "strategy": "text", "url": page.url}
        except Exception:
            pass

        await page.locator(target).first.click(timeout=8000)
        return {"clicked": target, "strategy": "css", "url": page.url}

    async def fill_form(self, field: str, value: str) -> dict[str, Any]:
        self.permissions.check_permission("browser", "fill_form", {"field": field, "length": len(value)})
        page = await self._require_page()
        for strategy, getter in (
            ("label", lambda: page.get_by_label(field, exact=False).first),
            ("placeholder", lambda: page.get_by_placeholder(field, exact=False).first),
            ("css", lambda: page.locator(field).first),
        ):
            try:
                loc = getter()
                if await loc.count() > 0:
                    await loc.fill(value, timeout=5000)
                    return {"field": field, "strategy": strategy, "ok": True}
            except Exception:
                continue
        raise RuntimeError(f"Could not locate form field matching '{field}'.")

    async def submit_form(self, target: str = "form") -> dict[str, Any]:
        page = await self._require_page()
        self.permissions.check_permission(
            "browser",
            "submit_form",
            {"target": target, "url": page.url},
            description=f"Submit form '{target}' on {page.url}. Review sensitive info before approving.",
        )
        loc = page.locator(target).first
        await loc.evaluate("(el) => el.tagName === 'FORM' ? el.submit() : el.click()")
        await page.wait_for_load_state("domcontentloaded", timeout=15000)
        return {"submitted": target, "url": page.url, "title": await page.title()}

    async def download_file(self, selector_or_text: str) -> dict[str, Any]:
        page = await self._require_page()
        self.permissions.check_permission(
            "browser",
            "download_file",
            {"target": selector_or_text, "url": page.url},
            description=f"Download file via '{selector_or_text}' from {page.url}",
        )
        downloads_dir = self.workspace.primary_root() / "downloads"
        downloads_dir.mkdir(parents=True, exist_ok=True)
        async with page.expect_download(timeout=30000) as download_info:
            await self.click_element(selector_or_text)
        download = await download_info.value
        dest = self.workspace.resolve_safe(downloads_dir / download.suggested_filename)
        await download.save_as(str(dest))
        return {"saved_path": str(dest), "filename": dest.name}

    async def extract_text(self, selector: str = "body", max_chars: int = 4000) -> dict[str, Any]:
        self.permissions.check_permission("browser", "extract_text", {"selector": selector})
        page = await self._require_page()
        text = await page.locator(selector).first.inner_text(timeout=10000)
        return {
            "url": page.url,
            "title": await page.title(),
            "text": text[:max_chars],
        }

    async def list_tabs(self) -> list[dict[str, Any]]:
        if not self._context:
            return []
        tabs: list[dict[str, Any]] = []
        for idx, p in enumerate(self._context.pages):
            if p.is_closed():
                continue
            tabs.append(
                {
                    "index": idx,
                    "url": p.url,
                    "title": await p.title(),
                    "active": p == self._page,
                }
            )
        return tabs

    async def new_tab(self, url: str = "") -> dict[str, Any]:
        await self.start()
        page = await self._context.new_page()
        self._attach_listeners(page)
        self._page = page
        if url.strip():
            return await self.open_url(url)
        return {"url": page.url, "tab_count": len(self._context.pages)}

    async def switch_tab(self, index: int) -> dict[str, Any]:
        if not self._context or index < 0 or index >= len(self._context.pages):
            raise IndexError(f"Tab index {index} is out of range.")
        self._page = self._context.pages[index]
        await self._page.bring_to_front()
        return {"index": index, "url": self._page.url, "title": await self._page.title()}

    async def close_tab(self, index: int | None = None) -> dict[str, Any]:
        if not self._context or not self._context.pages:
            return {"ok": False, "message": "No open tabs."}
        target = self._page if index is None else self._context.pages[index]
        await target.close()
        remaining = [p for p in self._context.pages if not p.is_closed()]
        self._page = remaining[-1] if remaining else None
        return {"ok": True, "remaining_tabs": len(remaining)}

    async def take_screenshot(self) -> dict[str, Any]:
        page = await self._require_page()
        if not self.screenshots_dir:
            raise RuntimeError("Screenshots directory is not configured.")
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        path = self.screenshots_dir / f"browser_{int(time.time() * 1000)}.png"
        await page.screenshot(path=str(path), full_page=False)
        return {"screenshot_path": str(path), "url": page.url, "title": await page.title()}

    async def detect_errors(self) -> dict[str, Any]:
        return {
            "console_errors": list(self._console_errors[-20:]),
            "page_errors": list(self._page_errors[-20:]),
            "url": self._page.url if self._page else "",
        }
