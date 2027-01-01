"""Runtime factory wiring all SKYPILOT AI engines and registering all tools."""

from __future__ import annotations

from dataclasses import dataclass

from app.agents.llm_client import LLMClient
from app.agents.registry import ToolRegistry
from app.browser.agent import BrowserAgent
from app.coding.agent import CodingAgent
from app.computer.controller import DesktopController
from app.computer.quick_actions import QuickActions
from app.config.settings import AppSettings, get_settings
from app.database.db import Database
from app.memory.store import MemoryStore
from app.planner.engine import AutonomousPlanner
from app.security.audit import AuditLogger
from app.security.permissions import PermissionManager
from app.security.vault import CredentialVault
from app.security.workspace import WorkspaceGuard
from app.vision.observer import ScreenObserver
from app.vision.ocr import OCREngine
from app.voice.assistant import VoiceAssistant


@dataclass
class AgentRuntime:
    settings: AppSettings
    db: Database
    memory: MemoryStore
    vault: CredentialVault
    audit: AuditLogger
    workspace: WorkspaceGuard
    permissions: PermissionManager
    llm: LLMClient
    computer: DesktopController
    quick: QuickActions
    ocr: OCREngine
    observer: ScreenObserver
    browser: BrowserAgent
    coding: CodingAgent
    voice: VoiceAssistant
    registry: ToolRegistry
    planner: AutonomousPlanner


def register_all_tools(
    registry: ToolRegistry,
    computer: DesktopController,
    quick: QuickActions,
    observer: ScreenObserver,
    browser: BrowserAgent,
    coding: CodingAgent,
) -> None:
    # Instant Everyday Quick Actions (Mark-XXXIX-OR style)
    registry.register("open_app", "computer", "Open a Windows application by name.", lambda app_name: computer.launch_application(app_name), {"app_name": "str"})
    registry.register("open_website", "browser", "Open a website alias or URL in the default browser.", quick.open_website, {"url_or_name": "str"})
    registry.register("youtube_play", "browser", "Search and play a YouTube video in the default browser.", quick.youtube_play, {"query": "str"})
    registry.register("weather_report", "browser", "Get a live weather report for a city.", quick.weather_report, {"city": "str"})
    registry.register("quick_web_search", "browser", "Fast web instant-answer search without launching Playwright.", quick.quick_web_search, {"query": "str"})
    registry.register("volume_control", "computer", "Adjust system volume (up, down, mute, unmute).", quick.volume_control, {"action": "str", "steps": "int=4"})
    registry.register("desktop_shortcut", "computer", "Run a Windows shortcut (minimize_all, maximize, refresh, new_tab, close_tab, lock, etc.).", quick.desktop_shortcut, {"action": "str"})
    registry.register("get_system_info", "computer", "Get live CPU, RAM, disk, battery, uptime, time and date.", quick.get_system_info)

    # Desktop Control Engine (14 required tools)
    registry.register("take_screenshot", "computer", "Capture desktop screenshot.", computer.take_screenshot, {"monitor_index": "int=1"})
    registry.register("click", "computer", "Left-click at screen coordinates.", computer.click, {"x": "int", "y": "int"})
    registry.register("click_mark", "computer", "BEST for desktop UI: click exact numbered Set-of-Marks element ID.", computer.click_mark, {"mark_id": "int"})
    registry.register("double_click_mark", "computer", "Double-click numbered Set-of-Marks element ID.", computer.double_click_mark, {"mark_id": "int"})
    registry.register("type_into_mark", "computer", "Click numbered UI mark and type text into it.", computer.type_into_mark, {"mark_id": "int", "text": "str", "press_enter": "bool=False"})
    registry.register("click_element_name", "computer", "Click a visible Windows control by its exact/partial name.", computer.click_element_name, {"name": "str"})
    registry.register("double_click", "computer", "Double-click at screen coordinates.", computer.double_click, {"x": "int", "y": "int"})
    registry.register("right_click", "computer", "Right-click at screen coordinates.", computer.right_click, {"x": "int", "y": "int"})
    registry.register("move_mouse", "computer", "Move mouse cursor to coordinates.", computer.move_mouse, {"x": "int", "y": "int"})
    registry.register("scroll", "computer", "Scroll up/down/left/right.", computer.scroll, {"direction": "str", "amount": "int=5"})
    registry.register("type_text", "computer", "Type text into focused control.", computer.type_text, {"text": "str"})
    registry.register("press_key", "computer", "Press a single keyboard key.", computer.press_key, {"key": "str"})
    registry.register("hotkey", "computer", "Press a hotkey combination (e.g. 'ctrl+s').", computer.hotkey, {"keys": "str|list"})
    registry.register("get_active_window", "computer", "Get foreground window title and process.", computer.get_active_window)
    registry.register("list_open_windows", "computer", "List all visible open desktop windows.", computer.list_open_windows)
    registry.register("switch_window", "computer", "Focus an open window by title/process name.", computer.switch_window, {"name": "str"})
    registry.register("launch_application", "computer", "Launch a desktop application by name.", computer.launch_application, {"name": "str"})
    registry.register("close_application", "computer", "Close a desktop application (requires confirmation).", computer.close_application, {"name": "str"})

    # Vision
    registry.register("observe_screen", "vision", "Observe screen with OpenCV, OCR, and optional vision LLM.", observer.observe, {"use_vision_llm": "bool=False"})

    # Browser Agent (Playwright DOM-first)
    registry.register("open_url", "browser", "Open a website URL in browser.", browser.open_url, {"url": "str"})
    registry.register("search_web", "browser", "Search the web via DuckDuckGo.", browser.search_web, {"query": "str"})
    registry.register("navigate", "browser", "Navigate back, forward, or reload.", browser.navigate, {"action": "str"})
    registry.register("get_accessibility_snapshot", "browser", "Extract interactive DOM elements and roles.", browser.get_accessibility_snapshot)
    registry.register("click_element", "browser", "Click a button/link by accessible name, text, or CSS.", browser.click_element, {"target": "str"})
    registry.register("fill_form", "browser", "Fill a form input by label, placeholder, or CSS.", browser.fill_form, {"field": "str", "value": "str"})
    registry.register("submit_form", "browser", "Submit a form (requires user confirmation).", browser.submit_form, {"target": "str='form'"})
    registry.register("download_file", "browser", "Download file into approved workspace.", browser.download_file, {"selector_or_text": "str"})
    registry.register("extract_text", "browser", "Extract visible text from page selector.", browser.extract_text, {"selector": "str='body'"})
    registry.register("list_tabs", "browser", "List open browser tabs.", browser.list_tabs)
    registry.register("new_tab", "browser", "Open a new browser tab.", browser.new_tab, {"url": "str=''"})
    registry.register("switch_tab", "browser", "Switch active browser tab by index.", browser.switch_tab, {"index": "int"})
    registry.register("close_tab", "browser", "Close current or indexed browser tab.", browser.close_tab, {"index": "int|None=None"})
    registry.register("browser_screenshot", "browser", "Take a screenshot of active browser tab.", browser.take_screenshot)
    registry.register("detect_browser_errors", "browser", "Inspect console and page errors.", browser.detect_errors)

    # Coding Agent (workspace-isolated)
    registry.register("list_dir", "coding", "List files in approved workspace directory.", coding.list_dir, {"path": "str='.'"})
    registry.register("read_file", "coding", "Read a file inside approved workspace.", coding.read_file, {"path": "str"})
    registry.register("write_file", "coding", "Create or edit a file in approved workspace.", coding.write_file, {"path": "str", "content": "str"})
    registry.register("delete_file", "coding", "Delete a file in workspace (requires confirmation).", coding.delete_file, {"path": "str"})
    registry.register("create_project", "coding", "Scaffold a project (python, html, java, c, cpp, javascript).", coding.create_project, {"name": "str", "template": "str='python'"})
    registry.register("run_command", "coding", "Run a shell command inside approved workspace.", coding.run_command, {"command": "str", "cwd": "str='.'"})
    registry.register("install_dependency", "coding", "Install pip/npm package (requires confirmation).", coding.install_dependency, {"package": "str", "manager": "str='pip'"})
    registry.register("run_tests", "coding", "Run pytest in approved workspace.", coding.run_tests, {"cwd": "str='.'"})


def build_runtime(settings: AppSettings | None = None) -> AgentRuntime:
    cfg = settings or get_settings()
    cfg.ensure_dirs()

    db = Database(cfg.db_path)
    memory = MemoryStore(db)
    vault = CredentialVault(cfg.vault_path, cfg.vault_key_path)
    audit = AuditLogger(db)
    workspace = WorkspaceGuard(cfg.allowed_workspaces)
    permissions = PermissionManager(audit=audit, require_confirmations=cfg.require_confirmations)
    llm = LLMClient(cfg, vault)
    computer = DesktopController(permissions=permissions, screenshots_dir=cfg.screenshots_dir)
    quick = QuickActions(permissions=permissions)
    ocr = OCREngine(tesseract_cmd=cfg.tesseract_cmd)
    observer = ScreenObserver(controller=computer, ocr=ocr, llm=llm, memory=memory)
    browser = BrowserAgent(permissions=permissions, workspace=workspace, screenshots_dir=cfg.screenshots_dir)
    coding = CodingAgent(workspace=workspace, permissions=permissions, llm=llm)
    voice = VoiceAssistant(cfg, vault)

    registry = ToolRegistry()
    register_all_tools(registry, computer, quick, observer, browser, coding)

    planner = AutonomousPlanner(
        llm=llm,
        registry=registry,
        observer=observer,
        permissions=permissions,
        db=db,
        memory=memory,
        max_steps=cfg.max_steps,
    )

    return AgentRuntime(
        settings=cfg,
        db=db,
        memory=memory,
        vault=vault,
        audit=audit,
        workspace=workspace,
        permissions=permissions,
        llm=llm,
        computer=computer,
        quick=quick,
        ocr=ocr,
        observer=observer,
        browser=browser,
        coding=coding,
        voice=voice,
        registry=registry,
        planner=planner,
    )
