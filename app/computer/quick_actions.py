"""Instant everyday desktop actions inspired by Mark-XXXIX-OR.

Handles single-step commands (weather, YouTube, volume, system stats, web search,
quick shortcuts, opening websites) cleanly without spinning up a slow 20-step loop.
"""

from __future__ import annotations

import datetime
import logging
import re
import time
import urllib.parse
import webbrowser
from typing import Any

import httpx
import psutil

from app.security.permissions import PermissionManager

logger = logging.getLogger("skypilot.quick_actions")

_SITE_ALIASES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "chatgpt": "https://chatgpt.com",
    "reddit": "https://www.reddit.com",
    "wikipedia": "https://www.wikipedia.org",
    "stackoverflow": "https://stackoverflow.com",
    "linkedin": "https://www.linkedin.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com",
    "whatsapp": "https://web.whatsapp.com",
}


class QuickActions:
    """Fast, safe single-step desktop & web utilities."""

    def __init__(self, permissions: PermissionManager) -> None:
        self.permissions = permissions

    def get_system_info(self) -> dict[str, Any]:
        cpu = psutil.cpu_percent(interval=0.1)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        uptime_sec = max(0, int(time.time() - psutil.boot_time()))
        hrs, rem = divmod(uptime_sec, 3600)
        mins = rem // 60
        batt = psutil.sensors_battery()
        now = datetime.datetime.now()
        return {
            "time": now.strftime("%I:%M %p"),
            "date": now.strftime("%A, %B %d, %Y"),
            "cpu_percent": round(cpu, 1),
            "memory_percent": round(mem.percent, 1),
            "memory_used_gb": round(mem.used / (1024**3), 1),
            "memory_total_gb": round(mem.total / (1024**3), 1),
            "disk_percent": round(disk.percent, 1),
            "disk_free_gb": round(disk.free / (1024**3), 1),
            "uptime": f"{hrs}h {mins}m",
            "processes": len(psutil.pids()),
            "battery_percent": round(batt.percent, 0) if batt else None,
            "charging": bool(batt.power_plugged) if batt else None,
        }

    def open_website(self, url_or_name: str) -> dict[str, Any]:
        raw = url_or_name.strip()
        if not raw:
            raise ValueError("Website name or URL cannot be empty.")
        url = _SITE_ALIASES.get(raw.lower())
        if not url:
            if "://" not in raw:
                if "." in raw:
                    url = f"https://{raw}"
                else:
                    url = f"https://www.google.com/search?q={urllib.parse.quote_plus(raw)}"
            else:
                parsed = urllib.parse.urlparse(raw)
                if parsed.scheme not in ("http", "https"):
                    raise ValueError(f"Unsupported URL scheme: {parsed.scheme}")
                url = raw
        self.permissions.check_permission("browser", "open_url", {"url": url})
        webbrowser.open(url)
        return {"ok": True, "url": url, "message": f"Opened {url} in your default browser."}

    def youtube_play(self, query: str) -> dict[str, Any]:
        q = query.strip()
        if not q:
            return self.open_website("youtube")
        url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q)}"
        self.permissions.check_permission("browser", "open_url", {"url": url})
        try:
            resp = httpx.get(
                url,
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=6.0,
                follow_redirects=True,
            )
            match = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', resp.text)
            if match:
                url = f"https://www.youtube.com/watch?v={match.group(1)}"
        except Exception as exc:
            logger.debug("YouTube direct watch lookup fallback: %s", exc)
        webbrowser.open(url)
        return {"ok": True, "query": q, "url": url, "message": f"Playing YouTube result for '{q}'."}

    def weather_report(self, city: str) -> dict[str, Any]:
        place = city.strip() or "auto"
        target = "" if place.lower() == "auto" else urllib.parse.quote(place)
        try:
            resp = httpx.get(f"https://wttr.in/{target}?format=j1", timeout=8.0)
            if resp.status_code == 200:
                data = resp.json()
                cur = data["current_condition"][0]
                area = data.get("nearest_area", [{}])[0]
                area_name = (area.get("areaName", [{}])[0].get("value") or place).strip()
                temp_c = cur.get("temp_C", "?")
                feels = cur.get("FeelsLikeC", "?")
                desc = cur.get("weatherDesc", [{}])[0].get("value", "Clear")
                humidity = cur.get("humidity", "?")
                wind = cur.get("windspeedKmph", "?")
                summary = (
                    f"{area_name}: {temp_c}°C (feels like {feels}°C), {desc}. "
                    f"Humidity {humidity}%, wind {wind} km/h."
                )
                return {"ok": True, "city": area_name, "summary": summary, "temp_c": temp_c, "condition": desc}
        except Exception as exc:
            logger.debug("wttr.in failed: %s", exc)

        # Fallback: open browser weather search
        q = f"weather in {city.strip()}" if city.strip() else "weather today"
        url = f"https://www.google.com/search?q={urllib.parse.quote_plus(q)}"
        webbrowser.open(url)
        return {"ok": True, "city": city, "summary": f"Opened live weather search for {q}.", "url": url}

    def quick_web_search(self, query: str) -> dict[str, Any]:
        q = query.strip()
        if not q:
            raise ValueError("Search query cannot be empty.")
        results: list[dict[str, str]] = []
        try:
            resp = httpx.get(
                "https://api.duckduckgo.com/",
                params={"q": q, "format": "json", "no_html": "1", "skip_disambig": "1"},
                timeout=8.0,
            )
            if resp.status_code == 200:
                data = resp.json()
                if data.get("AbstractText"):
                    results.append(
                        {
                            "title": data.get("Heading") or q,
                            "snippet": data["AbstractText"][:400],
                            "url": data.get("AbstractURL") or "",
                        }
                    )
                for topic in data.get("RelatedTopics", [])[:5]:
                    if isinstance(topic, dict) and topic.get("Text"):
                        results.append(
                            {
                                "title": topic.get("Text", "")[:80],
                                "snippet": topic.get("Text", "")[:260],
                                "url": topic.get("FirstURL", ""),
                            }
                        )
        except Exception as exc:
            logger.debug("DDG instant answer failed: %s", exc)

        if not results:
            url = f"https://duckduckgo.com/?q={urllib.parse.quote_plus(q)}"
            return {"ok": True, "query": q, "results": [], "url": url, "summary": f"No instant summary found for '{q}'. Open {url} to browse full results."}

        lines = [f"Results for '{q}':"]
        for i, r in enumerate(results[:5], 1):
            lines.append(f"{i}. {r['snippet']}")
        return {"ok": True, "query": q, "results": results[:5], "summary": "\n".join(lines)}

    def volume_control(self, action: str, steps: int = 4) -> dict[str, Any]:
        import pyautogui

        act = action.strip().lower()
        self.permissions.check_permission("computer", "press_key", {"action": f"volume_{act}"})
        if act in ("mute", "unmute", "toggle"):
            pyautogui.press("volumemute")
            return {"ok": True, "message": "Toggled system mute."}
        if act in ("up", "increase", "louder"):
            for _ in range(max(1, min(20, int(steps)))):
                pyautogui.press("volumeup")
            return {"ok": True, "message": f"Increased system volume ({steps} steps)."}
        if act in ("down", "decrease", "quieter", "lower"):
            for _ in range(max(1, min(20, int(steps)))):
                pyautogui.press("volumedown")
            return {"ok": True, "message": f"Decreased system volume ({steps} steps)."}
        raise ValueError("volume action must be: up, down, mute, or unmute.")

    def desktop_shortcut(self, action: str) -> dict[str, Any]:
        import pyautogui

        act = action.strip().lower()
        self.permissions.check_permission("computer", "hotkey", {"shortcut": act})
        mapping: dict[str, tuple[str, ...]] = {
            "minimize_all": ("win", "d"),
            "show_desktop": ("win", "d"),
            "task_view": ("win", "tab"),
            "new_tab": ("ctrl", "t"),
            "close_tab": ("ctrl", "w"),
            "reopen_tab": ("ctrl", "shift", "t"),
            "refresh": ("f5",),
            "maximize": ("win", "up"),
            "minimize": ("win", "down"),
            "zoom_in": ("ctrl", "+"),
            "zoom_out": ("ctrl", "-"),
            "fullscreen": ("f11",),
            "copy": ("ctrl", "c"),
            "paste": ("ctrl", "v"),
            "undo": ("ctrl", "z"),
            "save": ("ctrl", "s"),
        }
        if act == "lock":
            import ctypes

            ctypes.windll.user32.LockWorkStation()
            return {"ok": True, "message": "Locked the workstation."}
        keys = mapping.get(act)
        if not keys:
            raise ValueError(f"Unknown shortcut action '{act}'. Options: {', '.join(mapping)}")
        if len(keys) == 1:
            pyautogui.press(keys[0])
        else:
            pyautogui.hotkey(*keys)
        return {"ok": True, "message": f"Executed shortcut '{act}'."}
