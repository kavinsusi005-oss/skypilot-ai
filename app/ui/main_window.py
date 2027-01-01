"""Mark-XXXIX-OR / J.A.R.V.I.S. inspired MainWindow for SKYPILOT AI."""

from __future__ import annotations

import time
from typing import Any

import psutil
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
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
from app.ui.hud_canvas import (
    HUD_AMBER,
    HUD_GREEN,
    HUD_ORANGE,
    HUD_PRI,
    FileDropZone,
    HudOrbWidget,
    MetricBar,
    read_file_context,
)
from app.ui.pages import SettingsPage, TaskHistoryPage, VoiceAssistantPage
from app.ui.theme import FLUENT_DARK_QSS
from app.ui.widgets import MessageBubble, PermissionPromptBridge, ScreenshotPreview, TimelineEntry
from app.ui.workers import ObserveWorker, TaskWorker, VoiceTranscribeWorker
from app.voice.tts import LANGUAGE_LABELS


class MainWindow(QMainWindow):
    """Main desktop shell combining Mark-XXXIX-OR HUD feel with SKYPILOT AI autonomous tools."""

    def __init__(self, runtime: AgentRuntime) -> None:
        super().__init__()
        self.runtime = runtime
        self._agent_mode = "computer"
        self._conversation_id: str | None = None
        self._task_worker: TaskWorker | None = None
        self._observe_worker: ObserveWorker | None = None
        self._voice_worker: VoiceTranscribeWorker | None = None
        self._nav_buttons: dict[str, QPushButton] = {}
        self._last_net = psutil.net_io_counters()
        self._last_net_t = time.time()

        self.setWindowTitle(f"{runtime.settings.app_name} — J.A.R.V.I.S. Desktop Agent")
        self.resize(1240, 700)
        self.setMinimumSize(940, 580)
        self.setStyleSheet(FLUENT_DARK_QSS)

        self._prompt_bridge = PermissionPromptBridge(self)
        self.runtime.permissions.set_confirm_callback(self._prompt_bridge.ask)

        self._auto_observe_timer = QTimer(self)
        self._auto_observe_timer.timeout.connect(self._capture_now)

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick_hud)
        self._clock_timer.start(1000)

        self._metrics_timer = QTimer(self)
        self._metrics_timer.timeout.connect(self._update_metrics)
        self._metrics_timer.start(2000)

        self._build_ui()
        self._setup_shortcuts()
        self._update_status_pills()
        self._tick_hud()
        self._update_metrics()

        self._add_bubble(
            "assistant",
            "SKYPILOT AI online. Ask me anything directly or give a command:\n"
            "• Instant chat & Q&A  (e.g. 'hi', 'explain Python decorators')\n"
            "• Single-step actions  (e.g. 'open notepad', 'weather in Chennai', 'play lofi on youtube', 'volume up', 'system stats')\n"
            "• Autonomous tasks  (e.g. 'create a Python calculator project and run it')\n"
            "• Drop a file below to analyze code, logs, JSON, or text.",
            badge="Online",
        )
        QTimer.singleShot(150, self.prompt_input.setFocus)

    def _build_ui(self) -> None:
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Left HUD Sidebar (Animated Orb + SYS MONITOR + Nav) ---
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(208)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(10, 10, 10, 10)
        sb_layout.setSpacing(5)

        brand = QLabel("SKYPILOT AI")
        brand.setObjectName("BrandTitle")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb_layout.addWidget(brand)
        brand_sub = QLabel("MARK XXXIX HUD • AGENT CORE")
        brand_sub.setObjectName("BrandSub")
        brand_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb_layout.addWidget(brand_sub)

        self.hud_orb = HudOrbWidget()
        sb_layout.addWidget(self.hud_orb)

        mon_hdr = QLabel("◈ SYS MONITOR")
        mon_hdr.setObjectName("SectionTitle")
        sb_layout.addWidget(mon_hdr)

        self.bar_cpu = MetricBar("CPU", HUD_PRI)
        self.bar_mem = MetricBar("MEM", HUD_AMBER)
        self.bar_net = MetricBar("NET", HUD_GREEN)
        self.bar_dsk = MetricBar("DSK", HUD_ORANGE)
        for bar in (self.bar_cpu, self.bar_mem, self.bar_net, self.bar_dsk):
            sb_layout.addWidget(bar)

        self.sys_meta_lbl = QLabel("UP --:--  |  PROC --")
        self.sys_meta_lbl.setFont(QFont("Consolas", 7))
        self.sys_meta_lbl.setStyleSheet("color: #5ab8cc;")
        self.sys_meta_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb_layout.addWidget(self.sys_meta_lbl)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #0d3347;")
        sb_layout.addWidget(sep)

        nav_items = [
            ("new", "＋  New Chat"),
            ("computer", "🖥  Assistant / PC"),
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

        self.control_pill = QLabel("CONTROL: ENABLED")
        self.control_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb_layout.addWidget(self.control_pill)

        self.stop_btn = QPushButton("🛑 EMERGENCY STOP")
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
        right_panel.setMinimumWidth(250)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([740, 290])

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
        h_layout.setContentsMargins(16, 8, 16, 8)
        h_layout.setSpacing(10)

        self.mode_title = QLabel("J.A.R.V.I.S // Assistant")
        self.mode_title.setObjectName("PageTitle")
        h_layout.addWidget(self.mode_title)

        self.provider_pill = QLabel("")
        self.provider_pill.setObjectName("StatusPill")
        h_layout.addWidget(self.provider_pill)

        self.task_status_pill = QLabel("IDLE")
        self.task_status_pill.setObjectName("StatusPill")
        h_layout.addWidget(self.task_status_pill)
        h_layout.addStretch(1)

        self.lang_combo = QComboBox()
        self.lang_combo.setToolTip("Voice & reply language (Auto detects English, Tamil, Hindi, Telugu, Malayalam, Kannada, etc.)")
        self.lang_combo.setMinimumWidth(116)
        for code, label in LANGUAGE_LABELS:
            self.lang_combo.addItem(label, code)
        self.lang_combo.currentIndexChanged.connect(self._on_language_changed)
        h_layout.addWidget(self.lang_combo)

        self.voice_reply_cb = QCheckBox("🔊 Speak")
        self.voice_reply_cb.setChecked(True)
        self.voice_reply_cb.setToolTip("Speak replies aloud using multilingual neural voices")
        self.voice_reply_cb.toggled.connect(self._on_voice_reply_toggled)
        h_layout.addWidget(self.voice_reply_cb)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setEnabled(False)
        self.pause_btn.clicked.connect(self._toggle_pause)
        h_layout.addWidget(self.pause_btn)

        self.cancel_btn = QPushButton("Stop")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_task)
        h_layout.addWidget(self.cancel_btn)

        clock_col = QVBoxLayout()
        clock_col.setSpacing(0)
        self.clock_lbl = QLabel("00:00:00")
        self.clock_lbl.setFont(QFont("Consolas", 11, QFont.Weight.Bold))
        self.clock_lbl.setStyleSheet("color: #00d4ff;")
        self.clock_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        clock_col.addWidget(self.clock_lbl)
        self.date_lbl = QLabel("")
        self.date_lbl.setFont(QFont("Consolas", 7))
        self.date_lbl.setStyleSheet("color: #4a9aaa;")
        self.date_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        clock_col.addWidget(self.date_lbl)
        h_layout.addLayout(clock_col)
        layout.addWidget(header)

        # Chat scroll area
        self.chat_scroll = QScrollArea()
        self.chat_scroll.setWidgetResizable(True)
        self.chat_container = QWidget()
        self.chat_layout = QVBoxLayout(self.chat_container)
        self.chat_layout.setContentsMargins(16, 12, 16, 12)
        self.chat_layout.setSpacing(9)
        self.chat_layout.addStretch(1)
        self.chat_scroll.setWidget(self.chat_container)
        layout.addWidget(self.chat_scroll, 1)

        # Bottom composer wrap (Quick chips + File Drop Zone + Input box)
        comp_wrap = QWidget()
        cw_l = QVBoxLayout(comp_wrap)
        cw_l.setContentsMargins(14, 6, 14, 10)
        cw_l.setSpacing(6)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(6)
        quick_cmds = [
            ("Sys Stats", "system stats", "computer"),
            ("Open Notepad", "open notepad", "computer"),
            ("Weather", "weather", "computer"),
            ("Calc Project", "Create a Python project called calc, write a simple calculator program, and run it", "coding"),
            ("Play Music", "play lofi hip hop on youtube", "browser"),
        ]
        for label, cmd, mode in quick_cmds:
            chip = QPushButton(label)
            chip.setStyleSheet(
                "QPushButton { background: #011826; color: #8ffcff; border: 1px solid #144d69; "
                "border-radius: 10px; padding: 3px 9px; font-size: 11px; } "
                "QPushButton:hover { background: #032d45; border-color: #00d4ff; }"
            )
            chip.clicked.connect(lambda _=False, c=cmd, m=mode: self._fill_and_send(c, m))
            chips_row.addWidget(chip)
        chips_row.addStretch(1)
        cw_l.addLayout(chips_row)

        self.drop_zone = FileDropZone()
        cw_l.addWidget(self.drop_zone)

        composer = QFrame()
        composer.setObjectName("ComposerBar")
        composer.setMinimumHeight(54)
        c_layout = QHBoxLayout(composer)
        c_layout.setContentsMargins(8, 6, 8, 6)
        c_layout.setSpacing(8)

        self.mic_quick_btn = QPushButton("🎤")
        self.mic_quick_btn.setObjectName("MicBtn")
        self.mic_quick_btn.setFixedSize(40, 40)
        self.mic_quick_btn.setToolTip("Push-to-talk voice command")
        self.mic_quick_btn.clicked.connect(self._quick_voice_toggle)
        c_layout.addWidget(self.mic_quick_btn)

        self.prompt_input = QLineEdit()
        self.prompt_input.setMinimumHeight(40)
        self.prompt_input.setPlaceholderText(
            "Ask a question or give a command (e.g. 'hi', 'open chrome', 'weather in Delhi')…"
        )
        self.prompt_input.setStyleSheet(
            "QLineEdit { background: #000b11; color: #e6fcff; border: 1px solid #144d69; "
            "border-radius: 7px; padding: 8px 12px; font-size: 13.5px; } "
            "QLineEdit:focus { border: 1.5px solid #00d4ff; }"
        )
        self.prompt_input.returnPressed.connect(self._send_prompt)
        c_layout.addWidget(self.prompt_input, 1)

        self.send_btn = QPushButton("Send ▸")
        self.send_btn.setObjectName("PrimaryBtn")
        self.send_btn.setFixedSize(102, 40)
        self.send_btn.clicked.connect(self._send_prompt)
        c_layout.addWidget(self.send_btn)

        cw_l.addWidget(composer)
        layout.addWidget(comp_wrap)
        return page

    def _build_right_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("RightPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        obs_hdr = QHBoxLayout()
        lbl = QLabel("▸ OBSERVATION")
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
        tl_lbl = QLabel("▸ EXECUTION TIMELINE")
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
        self.tl_layout.setSpacing(5)
        self.tl_layout.addStretch(1)
        self.tl_scroll.setWidget(self.tl_container)
        layout.addWidget(self.tl_scroll, 2)

        log_lbl = QLabel("▸ ACTIVITY LOG")
        log_lbl.setObjectName("SectionTitle")
        layout.addWidget(log_lbl)
        self.activity_log = QPlainTextEdit()
        self.activity_log.setReadOnly(True)
        self.activity_log.setMaximumHeight(115)
        self.activity_log.setFont(QFont("Consolas", 8))
        self.activity_log.setPlaceholderText("Tool calls & results stream here…")
        layout.addWidget(self.activity_log)
        return panel

    def _setup_shortcuts(self) -> None:
        stop_shortcut = QShortcut(QKeySequence("Ctrl+Shift+Escape"), self)
        stop_shortcut.activated.connect(self._emergency_stop)

    # --- HUD Telemetry ---
    def _tick_hud(self) -> None:
        self.clock_lbl.setText(time.strftime("%H:%M:%S"))
        self.date_lbl.setText(time.strftime("%a %d %b %Y"))

    def _update_metrics(self) -> None:
        try:
            cpu = psutil.cpu_percent(interval=None)
            mem = psutil.virtual_memory().percent
            disk = psutil.disk_usage("/").percent
            nc = psutil.net_io_counters()
            now = time.time()
            dt = max(0.1, now - self._last_net_t)
            net_mb = ((nc.bytes_sent - self._last_net.bytes_sent) + (nc.bytes_recv - self._last_net.bytes_recv)) / (dt * 1024 * 1024)
            self._last_net = nc
            self._last_net_t = now
            net_str = f"{net_mb * 1024:.0f}KB/s" if net_mb < 1.0 else f"{net_mb:.1f}MB/s"

            self.bar_cpu.set_value(cpu, f"{cpu:.0f}%")
            self.bar_mem.set_value(mem, f"{mem:.0f}%")
            self.bar_net.set_value(min(100.0, net_mb * 10.0), net_str)
            self.bar_dsk.set_value(disk, f"{disk:.0f}%")

            up = int(now - psutil.boot_time())
            h, rem = divmod(up, 3600)
            m = rem // 60
            self.sys_meta_lbl.setText(f"UP {h:02d}:{m:02d}  |  PROC {len(psutil.pids())}")
        except Exception:
            pass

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
                "computer": "J.A.R.V.I.S // Assistant",
                "browser": "J.A.R.V.I.S // Browser",
                "coding": "J.A.R.V.I.S // Coding",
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
                "background: #3d0c16; color: #ff6680; border: 1px solid #ff3355; "
                "border-radius: 6px; padding: 4px; font-family: Consolas; font-size: 10px; font-weight: 700;"
            )
            self.hud_orb.set_state("STOPPED")
        elif self.runtime.permissions.computer_control_enabled:
            self.control_pill.setText("CONTROL: ENABLED")
            self.control_pill.setStyleSheet(
                "background: #02291c; color: #00ff88; border: 1px solid #00aa55; "
                "border-radius: 6px; padding: 4px; font-family: Consolas; font-size: 10px; font-weight: 700;"
            )
            self.hud_orb.set_state("IDLE")
        else:
            self.control_pill.setText("CONTROL: REVOKED")
            self.control_pill.setStyleSheet(
                "background: #2d2002; color: #ffcc00; border: 1px solid #aa8800; "
                "border-radius: 6px; padding: 4px; font-family: Consolas; font-size: 10px; font-weight: 700;"
            )

    # --- Chat & Timeline Helpers ---
    def _add_bubble(self, role: str, text: str, badge: str = "") -> None:
        bubble = MessageBubble(role, text, badge=badge)
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, bubble)
        QTimer.singleShot(
            30,
            lambda: self.chat_scroll.verticalScrollBar().setValue(self.chat_scroll.verticalScrollBar().maximum()),
        )

    def _add_timeline(self, phase: str, text: str) -> None:
        entry = TimelineEntry(phase, text)
        self.tl_layout.insertWidget(self.tl_layout.count() - 1, entry)
        QTimer.singleShot(
            30,
            lambda: self.tl_scroll.verticalScrollBar().setValue(self.tl_scroll.verticalScrollBar().maximum()),
        )

    def _clear_timeline(self) -> None:
        while self.tl_layout.count() > 1:
            item = self.tl_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    # --- Task Execution ---
    def _fill_and_send(self, command: str, mode: str) -> None:
        self._on_nav(mode)
        self.prompt_input.setText(command)
        self._send_prompt()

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
            self._add_bubble("system", "Still processing the previous command. Wait a moment or click Stop.")
            return
        if self.runtime.permissions.is_stopped:
            self.runtime.permissions.reset_emergency_stop()
            self._update_status_pills()

        attached_ctx = ""
        loaded_path = self.drop_zone.current_file()
        if loaded_path:
            attached_ctx = read_file_context(loaded_path)

        badge = f"{mode} + file" if loaded_path else mode
        self._add_bubble("user", goal, badge=badge)
        self.send_btn.setEnabled(False)
        self.pause_btn.setEnabled(True)
        self.cancel_btn.setEnabled(True)
        self.task_status_pill.setText("THINKING")
        self.hud_orb.set_state("THINKING")

        self._task_worker = TaskWorker(
            self.runtime,
            goal,
            mode,
            self._conversation_id,
            attached_file_context=attached_ctx,
            preferred_language=self.runtime.voice.language,
        )
        self._task_worker.event_emitted.connect(self._on_planner_event)
        self._task_worker.finished_result.connect(self._on_task_finished)
        self._task_worker.failed.connect(self._on_task_failed)
        self._task_worker.start()

    def _on_planner_event(self, evt: dict[str, Any]) -> None:
        etype = evt.get("type", "")
        if etype == "phase":
            phase = str(evt.get("phase", "")).upper()
            self.task_status_pill.setText(phase)
            self.hud_orb.set_state("THINKING" if phase in ("THINKING", "PLAN", "OBSERVE") else "ACTING")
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

    def _on_language_changed(self) -> None:
        code = str(self.lang_combo.currentData() or "auto")
        self.runtime.voice.set_language(code)

    def _on_voice_reply_toggled(self, enabled: bool) -> None:
        self.runtime.voice.tts.enabled = enabled
        if not enabled:
            self.runtime.voice.tts.stop()

    def _on_task_finished(self, result: dict[str, Any]) -> None:
        self._conversation_id = result.get("conversation_id") or self._conversation_id
        status = str(result.get("status", "done"))
        summary = str(result.get("summary", ""))
        route = str(result.get("route", "agent"))
        self._add_bubble("assistant", summary, badge=route if status == "replied" else status)
        if route != "reply":
            self._add_timeline("DONE", f"{status}: {summary[:200]}")
        if self.voice_reply_cb.isChecked() and summary:
            self.runtime.voice.speak(summary)
        self._reset_task_controls("READY")

    def _on_task_failed(self, err: str) -> None:
        self._add_bubble("assistant", f"Error: {err}", badge="error")
        self._add_timeline("ERROR", err)
        self._reset_task_controls("ERROR")

    def _reset_task_controls(self, status: str) -> None:
        self.send_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
        self.pause_btn.setText("Pause")
        self.cancel_btn.setEnabled(False)
        self.task_status_pill.setText(status.upper())
        self.hud_orb.set_state("IDLE")
        self.prompt_input.setFocus()

    def _toggle_pause(self) -> None:
        if self.runtime.permissions.is_paused:
            self.runtime.planner.resume()
            self.pause_btn.setText("Pause")
            self.task_status_pill.setText("RUNNING")
            self.hud_orb.set_state("ACTING")
        else:
            self.runtime.planner.pause()
            self.pause_btn.setText("Resume")
            self.task_status_pill.setText("PAUSED")
            self.hud_orb.set_state("IDLE")

    def _cancel_task(self) -> None:
        self.runtime.planner.request_cancel()
        self.task_status_pill.setText("STOPPING")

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
            self.preview.set_screenshot(path, f"{title[:34]} • {count} marks ({obs.get('source', '')})")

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
            self.hud_orb.set_state("LISTENING")
        else:
            self.mic_quick_btn.setProperty("recording", False)
            self.mic_quick_btn.setText("🎤")
            self.mic_quick_btn.setEnabled(False)
            self.mic_quick_btn.style().unpolish(self.mic_quick_btn)
            self.mic_quick_btn.style().polish(self.mic_quick_btn)
            self.hud_orb.set_state("THINKING")
            self._voice_worker = VoiceTranscribeWorker(self.runtime)
            self._voice_worker.transcribed.connect(self._on_quick_voice_text)
            self._voice_worker.failed.connect(self._on_quick_voice_err)
            self._voice_worker.start()

    def _on_quick_voice_text(self, text: str) -> None:
        self.mic_quick_btn.setEnabled(True)
        self.hud_orb.set_state("IDLE")
        if text:
            self.prompt_input.setText(text)
            self._send_prompt()

    def _on_quick_voice_err(self, err: str) -> None:
        self.mic_quick_btn.setEnabled(True)
        self.hud_orb.set_state("IDLE")
        self._add_bubble("system", f"Voice error: {err}")

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._auto_observe_timer.stop()
        self._clock_timer.stop()
        self._metrics_timer.stop()
        self.runtime.planner.request_cancel()
        self.runtime.voice.interrupt()
        super().closeEvent(event)
