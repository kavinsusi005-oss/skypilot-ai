"""Smart conversational & single-tool intent router inspired by Mark-XXXIX-OR.

Prevents the #1 failure mode where typing 'hi' or 'open notepad' launches a slow
20-step desktop screenshot loop that tries to click SKYPILOT AI's own UI.

Routing decision (fast single LLM call + instant heuristic fast-path):
1. `reply`      -> Direct conversational answer in 1-3 crisp sentences (zero screenshots!).
2. `tool`       -> Execute ONE tool directly (open_app, weather_report, youtube_play,
                   volume_control, open_website, get_system_info, quick_web_search,
                   desktop_shortcut, take_screenshot, list_open_windows, etc.) and report result.
3. `agent_task` -> Escalate ONLY true multi-step goals (3+ steps across tools, building
                   projects, browsing & extracting forms, multi-app workflows) to AutonomousPlanner.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.agents.llm_client import LLMClient, extract_json_object

logger = logging.getLogger("skypilot.router")

_GREETING_RE = re.compile(
    r"^\s*(hi|hii+|hey+|hello+|yo|sup|good\s+(morning|afternoon|evening|night)|how\s+are\s+you|thanks|thank\s+you|bye|goodbye|who\s+are\s+you|what\s+can\s+you\s+do)[!?. ]*$",
    re.IGNORECASE,
)

ROUTER_SYSTEM_PROMPT = """You are SKYPILOT AI, a sharp, fast, helpful Windows 11 desktop AI assistant inspired by JARVIS / Mark-XXXIX-OR.

Decide how to handle the user's message. Return strictly valid JSON with ONE of these three shapes:

1. Direct answer (greetings, chat, Q&A, explanations, advice, math, writing):
{"mode": "reply", "reply": "Concise, helpful answer (1-4 sentences, natural tone)."}

2. Single direct tool action (ANY single-step command — do NOT escalate to agent_task!):
{"mode": "tool", "tool": "<tool_name>", "args": { ... }, "speak": "Optional short confirmation phrase"}

Available direct tools:
- open_app(app_name)              — open installed Windows desktop apps: WhatsApp, Notepad, Chrome, VS Code, Calculator, Paint, Explorer, Terminal, Edge, Microsoft Store, Photos, Clock, Spotify, Telegram, Discord, etc.
- close_application(name)         — close an app (user confirms)
- open_website(url_or_name)       — open websites like YouTube, GitHub, Gmail, Google, or "whatsapp web" in default browser
- youtube_play(query)             — search and play a YouTube video
- weather_report(city)            — live weather report for a city (use "auto" if unspecified)
- quick_web_search(query)         — fast web answer / research lookup
- volume_control(action, steps)   — action: "up" | "down" | "mute" | "unmute"
- desktop_shortcut(action)        — "minimize_all" | "show_desktop" | "task_view" | "new_tab" | "close_tab" | "refresh" | "maximize" | "minimize" | "zoom_in" | "zoom_out" | "fullscreen" | "lock"
- get_system_info()               — CPU, RAM, disk, battery, uptime, current time and date
- take_screenshot()               — capture current desktop screenshot
- get_active_window()             — tell what window is currently focused
- list_open_windows()             — list open desktop windows
- switch_window(name)             — focus an open window by name
- list_dir(path)                  — list files in approved coding workspace
- read_file(path)                 — read a file in approved coding workspace

3. Complex multi-step autonomous task (ONLY when the goal genuinely needs 3+ steps across tools, e.g. "create a Python calculator project and run it", "open Notepad and type X", "search the web, extract data, and save to a file", "fill out a form on a website"):
{"mode": "agent_task", "agent_mode": "computer | browser | coding", "goal": "clear restatement of the goal"}

RULES:
- NEVER choose `agent_task` for greetings, small talk, simple questions, or single-step actions!
- NEVER try to click SKYPILOT AI's own chat box to reply to the user!
- Keep direct replies warm, clear, and concise.
- LANGUAGE RULE (CRITICAL): Reply in the EXACT same language the user wrote/spoke (e.g., English, Tamil / தமிழ், Hindi / हिन्दी, Telugu / తెలుగు, Malayalam / മലയാളം, Kannada / ಕನ್ನಡ, Bengali, Marathi, Gujarati, Punjabi, Urdu, or Romanized styles like Tanglish/Hinglish). If a Preferred Reply Language is specified, ALWAYS reply in that language using its native script (unless the user asks for transliteration).
- Always extract tool parameters (app_name, city, query, action) in English regardless of reply language!"""


async def route_message(
    llm: LLMClient,
    user_text: str,
    *,
    history: list[dict[str, str]] | None = None,
    active_mode: str = "computer",
    attached_file_context: str = "",
    preferred_language: str = "auto",
) -> dict[str, Any]:
    """Classify and route a user message into `reply`, `tool`, or `agent_task`."""
    cleaned = user_text.strip()
    if not cleaned:
        return {"mode": "reply", "reply": "How can I help you?"}

    # Instant zero-latency fast-path for simple greetings (only when language is auto/English)
    if _GREETING_RE.match(cleaned) and not attached_file_context and preferred_language in ("auto", "en-IN", "en-US"):
        low = cleaned.lower()
        if "thank" in low:
            return {"mode": "reply", "reply": "Anytime! Let me know what you'd like to do next."}
        if "bye" in low:
            return {"mode": "reply", "reply": "Goodbye! I'm here whenever you need me."}
        if "who are you" in low or "what can you do" in low:
            return {
                "mode": "reply",
                "reply": (
                    "I'm SKYPILOT AI, your Windows 11 desktop assistant. I can answer questions, open apps & websites, "
                    "check weather & system stats, control volume/shortcuts, analyze uploaded files, browse the web, "
                    "and scaffold or run code projects autonomously."
                ),
            }
        return {
            "mode": "reply",
            "reply": "Hey! I'm SKYPILOT AI and ready to help. Ask me a question, or give a command like 'open notepad', 'weather in Chennai', or 'create a Python calculator'.",
        }

    # Instant fast-path for common deterministic commands
    low = cleaned.lower()
    if not attached_file_context:
        if low in ("time", "what time is it", "what's the time", "date", "what is the date", "system stats", "system info", "cpu usage", "ram usage"):
            return {"mode": "tool", "tool": "get_system_info", "args": {}}
        if low in ("mute", "mute audio", "mute sound", "unmute"):
            return {"mode": "tool", "tool": "volume_control", "args": {"action": "mute"}}
        if low in ("volume up", "increase volume", "turn up volume", "louder"):
            return {"mode": "tool", "tool": "volume_control", "args": {"action": "up", "steps": 5}}
        if low in ("volume down", "decrease volume", "turn down volume", "quieter"):
            return {"mode": "tool", "tool": "volume_control", "args": {"action": "down", "steps": 5}}
        if low in ("take screenshot", "take a screenshot", "screenshot", "capture screen"):
            return {"mode": "tool", "tool": "take_screenshot", "args": {}}

        m_open = re.match(r"^(?:open|launch|start)\s+([a-zA-Z0-9 ._-]{2,32})$", low)
        if m_open:
            target = m_open.group(1).strip()
            if target in ("whatsapp web", "web whatsapp"):
                return {"mode": "tool", "tool": "open_website", "args": {"url_or_name": "whatsapp"}}
            if target in ("whatsapp", "whatsapp desktop", "notepad", "calculator", "calc", "paint", "explorer", "file explorer", "chrome", "google chrome", "edge", "vscode", "vs code", "terminal", "cmd", "powershell", "settings", "task manager", "store", "microsoft store", "photos", "clock", "telegram", "discord"):
                return {"mode": "tool", "tool": "open_app", "args": {"app_name": target}}
            if target in ("youtube", "google", "gmail", "github", "chatgpt", "reddit", "wikipedia", "linkedin", "netflix", "spotify"):
                return {"mode": "tool", "tool": "open_website", "args": {"url_or_name": target}}

        m_yt = re.match(r"^play\s+(.+?)(?:\s+on\s+youtube)?$", cleaned, re.IGNORECASE)
        if m_yt and ("youtube" in low or len(m_yt.group(1).split()) >= 2):
            return {"mode": "tool", "tool": "youtube_play", "args": {"query": m_yt.group(1).strip()}}

        m_weather = re.match(r"^(?:what(?:'s| is) the )?weather(?: in| for| at)?\s*([a-zA-Z\s]{0,40})\??$", cleaned, re.IGNORECASE)
        if m_weather:
            city = m_weather.group(1).strip() or "auto"
            return {"mode": "tool", "tool": "weather_report", "args": {"city": city}}

    if not llm.is_configured():
        return {
            "mode": "reply",
            "reply": (
                f"AI provider '{llm.active_provider()}' is not configured yet. "
                "Open Settings to add your Gemini, OpenRouter, OpenAI, or Anthropic API key (or start Ollama)."
            ),
        }

    messages: list[dict[str, str]] = []
    for msg in (history or [])[-8:]:
        if msg.get("role") in ("user", "assistant") and msg.get("content"):
            messages.append({"role": msg["role"], "content": msg["content"][:500]})

    lang_hint = ""
    if preferred_language and preferred_language != "auto":
        lang_hint = f"\n[Preferred Reply Language: {preferred_language} — reply in this language!]"
    user_payload = f"[Active UI tab: {active_mode}]{lang_hint}\nUser: {cleaned}"
    if attached_file_context:
        user_payload += f"\n\n[UPLOADED FILE CONTEXT]\n{attached_file_context[:4000]}"
    messages.append({"role": "user", "content": user_payload})

    try:
        raw = await llm.chat(
            messages,
            system_prompt=ROUTER_SYSTEM_PROMPT,
            temperature=0.2,
            json_mode=True,
            max_tokens=1024,
        )
        data = extract_json_object(raw)
        mode = str(data.get("mode", "reply")).lower().strip()
        if mode in ("reply", "tool", "agent_task"):
            return data
        return {"mode": "reply", "reply": raw.strip()}
    except Exception as exc:
        logger.debug("Router JSON fallback to direct chat: %s", exc)
        # If the model answered in plain prose instead of JSON, just reply directly!
        try:
            text = await llm.chat(
                messages,
                system_prompt="You are SKYPILOT AI, a concise and helpful Windows 11 desktop assistant. Answer clearly in 1-4 sentences.",
                temperature=0.4,
                json_mode=False,
                max_tokens=800,
            )
            return {"mode": "reply", "reply": text.strip()}
        except Exception as exc2:
            return {"mode": "reply", "reply": f"I couldn't reach {llm.active_provider()} ({exc2}). Check Settings or your connection."}
