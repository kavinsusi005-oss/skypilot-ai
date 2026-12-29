"""Primary Windows 11-inspired MainWindow for SKYPILOT AI."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.planner.task_manager import AgentRuntime
from app.ui.pages import SettingsPage, TaskHistoryPage, VoiceAssistantPage
from app.ui.theme import FLUENT_DARK_QSS
from app.ui.widgets import MessageBubble, PermissionPromptBridge, ScreenshotPreview, TimelineEntry
from app.ui.workers import ObserveWorker, TaskWorker, VoiceTranscribeWorker


class MainWindow(QMainWindow):
    """Main desktop shell integrating chat, live screen observation, timeline, and all agents."""

    def __init__(self, runtime: AgentRuntime) -> None:
        super().__init__()
        self.runtime = runtime
        self._agent_mode = "computer"
        self._conversation_id: str | None = None
        self._task_worker: TaskWorker | None = None
        self._observe_worker: ObserveWorker | None = None
        self._voice_worker: VoiceTranscribeWorker | None = None
        self._nav_buttons: dict[str, QPushButton] = {}

        self.setWindowTitle(f"{runtime.settings.app_name} — Autonomous Desktop Agent")
        self.resize(1220, 680)
        self.setMinimumSize(900, 560)
        self.setStyleSheet(FLUENT_DARK_QSS)

        self._prompt_bridge = PermissionPromptBridge(self)
        self.runtime.permissions.set_confirm_callback(self._prompt_bridge.ask)

        self._auto_observe_timer = QTimer(self)
        self._auto_observe_timer.timeout.connect(self._capture_now)

        self._build_ui()
        self._setup_shortcuts()
        self._update_status_pills()
        self._add_bubble(
            "assistant",
            "Welcome to SKYPILOT AI. Type a command in the box below (or click a quick chip) and press Enter.\n\n"
            "• Computer Agent: Observe desktop, click UI marks, type, launch & operate apps.\n"
            "• Browser Agent: DOM-first Chrome/Edge browsing, search, forms & extraction.\n"
            "• Coding Agent: Scaffold projects, edit code, run commands & tests inside your workspace.\n\n"
            "Tip: Press Ctrl+Shift+Esc anytime for Emergency STOP.",
            badge="Ready",
        )
        QTimer.singleShot(150, self.prompt_input.setFocus)

    def _build_ui(self) -> None:
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Left Sidebar ---
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(200)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(14, 18, 14, 16)
        sb_layout.setSpacing(6)

        brand = QLabel("SKYPILOT AI")
        brand.setObjectName("BrandTitle")
        sb_layout.addWidget(brand)
        brand_sub = QLabel("Autonomous Desktop Agent")
        brand_sub.setObjectName("BrandSub")
        sb_layout.addWidget(brand_sub)
        sb_layout.addSpacing(14)

        nav_items = [
            ("new", "＋  New Conversation"),
            ("computer", "🖥  Computer Agent"),
            ("browser", "🌐  Browser Agent"),
            ("coding", "💻  Coding Agent"),
            ("voice", "🎤  Voice Assistant"),
            ("history", "🕘  Task History"),
            ("settings", "⚙  Settings"),
        ]
        for key, label in nav_items:
            btn = QPushButton(label)
            btn.setObjectName("NavBtn")
            btn.setProperty("active", key == "computer")
            btn.clicked.connect(lambda _=False, k=key: self._on_nav(k))
            sb_layout.addWidget(btn)
            self._nav_buttons[key] = btn

        sb_layout.addStretch(1)

        self.control_pill = QLabel("Control: ENABLED")
        self.control_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.control_pill.setStyleSheet(
            "background: #143225; color: #4ade80; border: 1px solid #166534; "
            "border-radius: 8px; padding: 5px; font-size: 11px; font-weight: 600;"
        )
        sb_layout.addWidget(self.control_pill)

        self.stop_btn = QPushButton("🛑  EMERGENCY STOP")
        self.stop_btn.setObjectName("StopBtn")
        self.stop_btn.clicked.connect(self._emergency_stop)
        sb_layout.addWidget(self.stop_btn)

        root_layout.addWidget(sidebar)

        # --- Center + Right Splitter ---
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(1)

        self.stack = QStackedWidget()
        self.workspace_page = self._build_workspace_page()
        self.voice_page = VoiceAssistantPage(self.runtime)
        self.voice_page.command_submitted.connect(self._submit_voice_command)
        self.history_page = TaskHistoryPage(self.runtime)
        self.history_page.retry_requested.connect(self._retry_task)
        self.settings_page = SettingsPage(self.runtime)
        self.settings_page.settings_saved.connect(self._update_status_pills)

        self.stack.addWidget(self.workspace_page)  # 0
        self.stack.addWidget(self.voice_page)      # 1
        self.stack.addWidget(self.history_page)    # 2
        self.stack.addWidget(self.settings_page)   # 3
        splitter.addWidget(self.stack)

        right_panel = self._build_right_panel()
        right_panel.setMinimumWidth(260)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([720, 300])

        root_layout.addWidget(splitter, 1)
        self.setCentralWidget(root)

    def _build_workspace_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header bar
        header = QFrame()
        header.setObjectName("HeaderBar")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(20, 12, 20, 12)
        h_layout.setSpacing(10)

        self.mode_title = QLabel("Computer Agent")
        self.mode_title.setObjectName("PageTitle")
        h_layout.addWidget(self.mode_title)

        self.provider_pill = QLabel("")
        self.provider_pill.setObjectName("StatusPill")
        h_layout.addWidget(self.provider_pill)

        self.task_status_pill = QLabel("Idle")
        self.task_status_pill.setObjectName("StatusPill")
        h_layout.addWidget(self.task_status_pill)
        h_layout.addStretch(1)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setEnabled(False)
        self.pause_btn.clicked.connect(self._toggle_pause)
        h_layout.addWidget(self.pause_btn)

        self.cancel_btn = QPushButton("Stop Task")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_task)
        h_layout.addWidget(self.cancel_btn)
        layout.addWidget(header)

        # Chat scroll area
        self.chat_scroll = QScrollArea()
        self.chat_scroll.setWidgetResizable(True)
        self.chat_container = QWidget()
        self.chat_layout = QVBoxLayout(self.chat_container)
        self.chat_layout.setContentsMargins(20, 16, 20, 16)
        self.chat_layout.setSpacing(10)
        self.chat_layout.addStretch(1)
        self.chat_scroll.setWidget(self.chat_container)
        layout.addWidget(self.chat_scroll, 1)

        # Composer area (always pinned at bottom, clearly visible)
        comp_wrap = QWidget()
        cw_l = QVBoxLayout(comp_wrap)
        cw_l.setContentsMargins(16, 8, 16, 12)
        cw_l.setSpacing(6)

        # Quick command suggestion chips
        chips_row = QHBoxLayout()
        chips_row.setSpacing(6)
        quick_cmds = [
            ("Open Notepad", "Open Notepad and type Hello from SKYPILOT AI", "computer"),
            ("Calc Project", "Create a Python project called calc, write a simple calculator program, and run it", "coding"),
            ("Web Search", "Search the web for latest AI news and summarize the top results", "browser"),
            ("Inspect Screen", "Take a screenshot and tell me what is currently open", "computer"),
        ]
        for label, cmd, mode in quick_cmds:
            chip = QPushButton(label)
            chip.setStyleSheet(
                "QPushButton { background: #1c222e; color: #93c5fd; border: 1px solid #2d3b54; "
                "border-radius: 12px; padding: 3px 9px; font-size: 11px; } "
                "QPushButton:hover { background: #263147; border-color: #4f8cff; }"
            )
            chip.clicked.connect(lambda _=False, c=cmd, m=mode: self._fill_and_send(c, m))
            chips_row.addWidget(chip)
        chips_row.addStretch(1)
        cw_l.addLayout(chips_row)

        composer = QFrame()
        composer.setObjectName("ComposerBar")
        composer.setMinimumHeight(56)
        c_layout = QHBoxLayout(composer)
        c_layout.setContentsMargins(10, 8, 10, 8)
        c_layout.setSpacing(10)

        self.mic_quick_btn = QPushButton("🎤")
        self.mic_quick_btn.setObjectName("MicBtn")
        self.mic_quick_btn.setFixedSize(40, 40)
        self.mic_quick_btn.setToolTip("Push-to-talk voice command")
        self.mic_quick_btn.clicked.connect(self._quick_voice_toggle)
        c_layout.addWidget(self.mic_quick_btn)

        self.prompt_input = QLineEdit()
        self.prompt_input.setMinimumHeight(40)
        self.prompt_input.setPlaceholderText(
            "Type your command here (e.g. 'Open Notepad and type hello') — press Enter to run"
        )
        self.prompt_input.setStyleSheet(
            "QLineEdit { background: #12151c; color: #f8fafc; border: 1px solid #2e3748; "
            "border-radius: 8px; padding: 8px 12px; font-size: 14px; } "
            "QLineEdit:focus { border: 1.5px solid #60a5fa; }"
        )
        self.prompt_input.returnPressed.connect(self._send_prompt)
        c_layout.addWidget(self.prompt_input, 1)

        self.send_btn = QPushButton("Send →")
        self.send_btn.setObjectName("PrimaryBtn")
        self.send_btn.setFixedSize(108, 40)
        self.send_btn.clicked.connect(self._send_prompt)
        c_layout.addWidget(self.send_btn)

        cw_l.addWidget(composer)
        layout.addWidget(comp_wrap)
        return page

    def _fill_and_send(self, command: str, mode: str) -> None:
        self._on_nav(mode)
        self.prompt_input.setText(command)
        self._send_prompt()

    def _build_right_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("RightPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        obs_hdr = QHBoxLayout()
        lbl = QLabel("OBSERVATION")
        lbl.setObjectName("SectionTitle")
        obs_hdr.addWidget(lbl)
        obs_hdr.addStretch(1)
        self.auto_obs_cb = QCheckBox("Auto")
        self.auto_obs_cb.toggled.connect(self._toggle_auto_observe)
        obs_hdr.addWidget(self.auto_obs_cb)
        cap_btn = QPushButton("Capture")
        cap_btn.clicked.connect(self._capture_now)
        obs_hdr.addWidget(cap_btn)
        layout.addLayout(obs_hdr)

        self.preview = ScreenshotPreview()
        layout.addWidget(self.preview, 2)

        tl_hdr = QHBoxLayout()
        tl_lbl = QLabel("LIVE EXECUTION TIMELINE")
        tl_lbl.setObjectName("SectionTitle")
        tl_hdr.addWidget(tl_lbl)
        tl_hdr.addStretch(1)
        clear_tl = QPushButton("Clear")
        clear_tl.clicked.connect(self._clear_timeline)
        tl_hdr.addWidget(clear_tl)
        layout.addLayout(tl_hdr)

        self.tl_scroll = QScrollArea()
        self.tl_scroll.setWidgetResizable(True)
        self.tl_container = QWidget()
        self.tl_layout = QVBoxLayout(self.tl_container)
        self.tl_layout.setContentsMargins(2, 2, 2, 2)
        self.tl_layout.setSpacing(6)
        self.tl_layout.addStretch(1)
        self.tl_scroll.setWidget(self.tl_container)
        layout.addWidget(self.tl_scroll, 2)

        log_lbl = QLabel("TOOL ACTIVITY LOG")
        log_lbl.setObjectName("SectionTitle")
        layout.addWidget(log_lbl)
        self.activity_log = QPlainTextEdit()
        self.activity_log.setReadOnly(True)
        self.activity_log.setMaximumHeight(130)
        self.activity_log.setPlaceholderText("Tool calls and observations will stream here…")
        layout.addWidget(self.activity_log)
        return panel

    def _setup_shortcuts(self) -> None:
        stop_shortcut = QShortcut(QKeySequence("Ctrl+Shift+Escape"), self)
        stop_shortcut.activated.connect(self._emergency_stop)

    # --- Navigation ---
    def _on_nav(self, key: str) -> None:
        for k, btn in self._nav_buttons.items():
            btn.setProperty("active", k == key)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        if key == "new":
            self._new_conversation()
            self._on_nav(self._agent_mode)
            return
        if key in ("computer", "browser", "coding"):
            self._agent_mode = key
            titles = {
                "computer": "Computer Agent",
                "browser": "Browser Agent",
                "coding": "Coding Agent",
            }
            self.mode_title.setText(titles[key])
            self.stack.setCurrentIndex(0)
        elif key == "voice":
            self.stack.setCurrentIndex(1)
        elif key == "history":
            self.history_page.refresh()
            self.stack.setCurrentIndex(2)
        elif key == "settings":
            self.stack.setCurrentIndex(3)

    def _new_conversation(self) -> None:
        self._conversation_id = None
        while self.chat_layout.count() > 1:
            item = self.chat_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._clear_timeline()
        self._add_bubble("system", "Started a new conversation.")

    def _update_status_pills(self) -> None:
        cfg_ok = self.runtime.llm.is_configured()
        state = "ready" if cfg_ok else "no key"
        self.provider_pill.setText(f"{self.runtime.settings.provider}:{self.runtime.settings.model} ({state})")

        if self.runtime.permissions.is_stopped:
            self.control_pill.setText("EMERGENCY STOPPED")
            self.control_pill.setStyleSheet(
                "background: #3f1515; color: #f87171; border: 1px solid #991b1b; "
                "border-radius: 8px; padding: 5px; font-size: 11px; font-weight: 700;"
            )
        elif self.runtime.permissions.computer_control_enabled:
            self.control_pill.setText("Control: ENABLED")
            self.control_pill.setStyleSheet(
                "background: #143225; color: #4ade80; border: 1px solid #166534; "
                "border-radius: 8px; padding: 5px; font-size: 11px; font-weight: 600;"
            )
        else:
            self.control_pill.setText("Control: REVOKED")
            self.control_pill.setStyleSheet(
                "background: #3b2d14; color: #fbbf24; border: 1px solid #92400e; "
                "border-radius: 8px; padding: 5px; font-size: 11px; font-weight: 600;"
            )

    # --- Chat & Timeline Helpers ---
    def _add_bubble(self, role: str, text: str, badge: str = "") -> None:
        bubble = MessageBubble(role, text, badge=badge)
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, bubble)
        QTimer.singleShot(30, lambda: self.chat_scroll.verticalScrollBar().setValue(self.chat_scroll.verticalScrollBar().maximum()))

    def _add_timeline(self, phase: str, text: str) -> None:
        entry = TimelineEntry(phase, text)
        self.tl_layout.insertWidget(self.tl_layout.count() - 1, entry)
        QTimer.singleShot(30, lambda: self.tl_scroll.verticalScrollBar().setValue(self.tl_scroll.verticalScrollBar().maximum()))

    def _clear_timeline(self) -> None:
        while self.tl_layout.count() > 1:
            item = self.tl_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    # --- Task Execution ---
    def _send_prompt(self) -> None:
        goal = self.prompt_input.text().strip()
        if not goal:
            return
        self.prompt_input.clear()
        self._start_task(goal, self._agent_mode)

    def _submit_voice_command(self, text: str) -> None:
        self._on_nav(self._agent_mode)
        self._start_task(text, self._agent_mode)

    def _retry_task(self, goal: str, mode: str) -> None:
        self._on_nav(mode if mode in ("computer", "browser", "coding") else "computer")
        self._start_task(goal, mode)

    def _start_task(self, goal: str, mode: str) -> None:
        if self._task_worker and self._task_worker.isRunning():
            self._add_bubble("system", "A task is already running. Pause or stop it before starting another.")
            return
        if self.runtime.permissions.is_stopped:
            self.runtime.permissions.reset_emergency_stop()
            self._update_status_pills()

        self._add_bubble("user", goal, badge=mode)
        self._clear_timeline()
        self.send_btn.setEnabled(False)
        self.pause_btn.setEnabled(True)
        self.cancel_btn.setEnabled(True)
        self.task_status_pill.setText("Running")

        self._task_worker = TaskWorker(self.runtime, goal, mode, self._conversation_id)
        self._task_worker.event_emitted.connect(self._on_planner_event)
        self._task_worker.finished_result.connect(self._on_task_finished)
        self._task_worker.failed.connect(self._on_task_failed)
        self._task_worker.start()

    def _on_planner_event(self, evt: dict[str, Any]) -> None:
        etype = evt.get("type", "")
        if etype == "phase":
            phase = str(evt.get("phase", ""))
            self.task_status_pill.setText(phase)
            self._add_timeline(phase, str(evt.get("message", "")))
        elif etype == "plan":
            steps = evt.get("steps", [])
            plan_txt = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(steps))
            self._add_timeline("PLAN", plan_txt)
        elif etype == "thought":
            thought = str(evt.get("thought", ""))
            tool = str(evt.get("tool", ""))
            self._add_timeline("ACT", f"{thought}\n→ {tool}({evt.get('args', {})})")
        elif etype == "tool_call":
            self.activity_log.appendPlainText(f"CALL  {evt.get('tool')} {evt.get('args')}")
        elif etype == "tool_result":
            ok = evt.get("ok", False)
            msg = evt.get("output") if ok else evt.get("error")
            self.activity_log.appendPlainText(f"{'OK   ' if ok else 'ERR  '} {evt.get('tool')}: {str(msg)[:200]}")
            self._add_timeline("TOOL" if ok else "ERROR", f"{evt.get('tool')}: {str(msg)[:180]}")
        elif etype == "verify":
            status = "PASS" if evt.get("succeeded") else "WARN"
            self._add_timeline("VERIFY", f"[{status}] {evt.get('explanation')} (Δ={evt.get('screen_diff')})")
        elif etype == "screenshot":
            self.preview.set_screenshot(str(evt.get("path", "")), "Agent observation")
        elif etype == "error":
            self._add_timeline("ERROR", str(evt.get("message", "")))

    def _on_task_finished(self, result: dict[str, Any]) -> None:
        self._conversation_id = result.get("conversation_id") or self._conversation_id
        status = str(result.get("status", "done"))
        summary = str(result.get("summary", ""))
        self._add_bubble("assistant", summary, badge=status)
        self._add_timeline("DONE", f"{status}: {summary[:200]}")
        self._reset_task_controls(status)

    def _on_task_failed(self, err: str) -> None:
        self._add_bubble("assistant", f"Task execution error: {err}", badge="error")
        self._add_timeline("ERROR", err)
        self._reset_task_controls("failed")

    def _reset_task_controls(self, status: str) -> None:
        self.send_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
        self.pause_btn.setText("Pause")
        self.cancel_btn.setEnabled(False)
        self.task_status_pill.setText(status.capitalize())

    def _toggle_pause(self) -> None:
        if self.runtime.permissions.is_paused:
            self.runtime.planner.resume()
            self.pause_btn.setText("Pause")
            self.task_status_pill.setText("Running")
        else:
            self.runtime.planner.pause()
            self.pause_btn.setText("Resume")
            self.task_status_pill.setText("Paused")

    def _cancel_task(self) -> None:
        self.runtime.planner.request_cancel()
        self.task_status_pill.setText("Cancelling…")

    def _emergency_stop(self) -> None:
        self.runtime.permissions.trigger_emergency_stop()
        self.runtime.planner.request_cancel()
        self.runtime.voice.interrupt()
        self._auto_observe_timer.stop()
        self.auto_obs_cb.setChecked(False)
        self._update_status_pills()
        self._add_timeline("ERROR", "EMERGENCY STOP ACTIVATED — all actions halted.")
        self._add_bubble("system", "Emergency STOP activated. All active automation has been halted.")

    # --- Observation ---
    def _toggle_auto_observe(self, enabled: bool) -> None:
        if enabled:
            ms = max(500, int(self.runtime.settings.screenshot_interval_sec * 1000))
            self._auto_observe_timer.start(ms)
            self._capture_now()
        else:
            self._auto_observe_timer.stop()

    def _capture_now(self) -> None:
        if self._observe_worker and self._observe_worker.isRunning():
            return
        self._observe_worker = ObserveWorker(self.runtime, use_vision_llm=False)
        self._observe_worker.observed.connect(self._on_observed)
        self._observe_worker.failed.connect(lambda err: self.activity_log.appendPlainText(f"OBS ERR: {err}"))
        self._observe_worker.start()

    def _on_observed(self, obs: dict[str, Any]) -> None:
        path = str(obs.get("annotated_screenshot_path") or obs.get("screenshot_path") or "")
        title = str(obs.get("active_window", "Desktop"))
        count = len(obs.get("elements", []))
        if path:
            self.preview.set_screenshot(path, f"{title[:36]} • {count} marked controls ({obs.get('source', '')})")

    # --- Quick voice push-to-talk from composer ---
    def _quick_voice_toggle(self) -> None:
        if not self.runtime.voice.stt.is_recording:
            try:
                self.runtime.voice.begin_listening()
            except Exception as exc:
                self._add_bubble("system", f"Microphone error: {exc}")
                return
            self.mic_quick_btn.setProperty("recording", True)
            self.mic_quick_btn.setText("⏹")
            self.mic_quick_btn.style().unpolish(self.mic_quick_btn)
            self.mic_quick_btn.style().polish(self.mic_quick_btn)
        else:
            self.mic_quick_btn.setProperty("recording", False)
            self.mic_quick_btn.setText("🎤")
            self.mic_quick_btn.setEnabled(False)
            self.mic_quick_btn.style().unpolish(self.mic_quick_btn)
            self.mic_quick_btn.style().polish(self.mic_quick_btn)
            self._voice_worker = VoiceTranscribeWorker(self.runtime)
            self._voice_worker.transcribed.connect(self._on_quick_voice_text)
            self._voice_worker.failed.connect(self._on_quick_voice_err)
            self._voice_worker.start()

    def _on_quick_voice_text(self, text: str) -> None:
        self.mic_quick_btn.setEnabled(True)
        if text:
            self.prompt_input.setText(text)
            self._send_prompt()

    def _on_quick_voice_err(self, err: str) -> None:
        self.mic_quick_btn.setEnabled(True)
        self._add_bubble("system", f"Voice error: {err}")

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._auto_observe_timer.stop()
        self.runtime.planner.request_cancel()
        self.runtime.voice.interrupt()
        super().closeEvent(event)
