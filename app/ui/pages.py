"""Secondary dashboard pages: Voice Assistant, Task History/Audit, and Settings."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.config.settings import DEFAULT_MODELS, save_env_override
from app.planner.task_manager import AgentRuntime
from app.ui.workers import ConnectionTestWorker, VoiceTranscribeWorker


class VoiceAssistantPage(QWidget):
    """Dedicated push-to-talk voice assistant page with opt-in wake word and TTS controls."""

    command_submitted = Signal(str)

    def __init__(self, runtime: AgentRuntime, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self._worker: VoiceTranscribeWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        title = QLabel("Voice Assistant")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        sub = QLabel(
            "Use push-to-talk to speak commands. SKYPILOT AI never records continuously without explicit permission."
        )
        sub.setStyleSheet("color: #94a3b8;")
        layout.addWidget(sub)

        card = QFrame()
        card.setObjectName("Card")
        card_l = QVBoxLayout(card)
        card_l.setContentsMargins(24, 24, 24, 24)
        card_l.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_l.setSpacing(12)

        self.status_lbl = QLabel("Idle — Ready to listen")
        self.status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_lbl.setStyleSheet("font-size: 15px; font-weight: 600; color: #cbd5e1;")
        card_l.addWidget(self.status_lbl)

        self.mic_btn = QPushButton("🎤  Start Push-to-Talk")
        self.mic_btn.setObjectName("MicBtn")
        self.mic_btn.setMinimumSize(220, 52)
        self.mic_btn.clicked.connect(self._toggle_recording)
        card_l.addWidget(self.mic_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        btns = QHBoxLayout()
        interrupt_btn = QPushButton("Interrupt Speech")
        interrupt_btn.clicked.connect(self._interrupt)
        btns.addWidget(interrupt_btn)
        test_tts_btn = QPushButton("Test Voice Output")
        test_tts_btn.clicked.connect(lambda: self.runtime.voice.speak("SKYPILOT AI voice output is ready."))
        btns.addWidget(test_tts_btn)
        card_l.addLayout(btns)

        self.wake_cb = QCheckBox(
            f"Enable optional wake-word prefix stripping ('{self.runtime.settings.wake_word}')"
        )
        self.wake_cb.setChecked(self.runtime.voice.wake_word_enabled)
        self.wake_cb.toggled.connect(self._toggle_wake_word)
        card_l.addWidget(self.wake_cb, alignment=Qt.AlignmentFlag.AlignCenter)

        ok, msg = self.runtime.voice.stt.is_microphone_available()
        mic_info = QLabel(f"Microphone status: {msg}")
        mic_info.setStyleSheet(f"font-size: 11px; color: {'#4ade80' if ok else '#f59e0b'};")
        card_l.addWidget(mic_info, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(card)

        lbl = QLabel("TRANSCRIPT LOG")
        lbl.setObjectName("SectionTitle")
        layout.addWidget(lbl)

        self.transcript_box = QTextEdit()
        self.transcript_box.setReadOnly(True)
        self.transcript_box.setPlaceholderText("Spoken commands will appear here…")
        layout.addWidget(self.transcript_box, 1)

    def _toggle_wake_word(self, checked: bool) -> None:
        self.runtime.voice.wake_word_enabled = checked
        save_env_override({"WAKE_WORD_ENABLED": "true" if checked else "false"})

    def _interrupt(self) -> None:
        self.runtime.voice.interrupt()
        self.mic_btn.setProperty("recording", False)
        self.mic_btn.setText("🎤  Start Push-to-Talk")
        self.mic_btn.style().unpolish(self.mic_btn)
        self.mic_btn.style().polish(self.mic_btn)
        self.status_lbl.setText("Interrupted.")

    def _toggle_recording(self) -> None:
        if not self.runtime.voice.stt.is_recording:
            try:
                self.runtime.voice.begin_listening()
            except Exception as exc:
                self.status_lbl.setText(f"Microphone error: {exc}")
                return
            self.mic_btn.setProperty("recording", True)
            self.mic_btn.setText("⏹  Stop & Transcribe")
            self.mic_btn.style().unpolish(self.mic_btn)
            self.mic_btn.style().polish(self.mic_btn)
            self.status_lbl.setText("🔴 Listening… click again when finished speaking.")
        else:
            self.mic_btn.setEnabled(False)
            self.mic_btn.setProperty("recording", False)
            self.mic_btn.setText("⏳  Transcribing…")
            self.mic_btn.style().unpolish(self.mic_btn)
            self.mic_btn.style().polish(self.mic_btn)
            self.status_lbl.setText("Transcribing captured audio…")
            self._worker = VoiceTranscribeWorker(self.runtime)
            self._worker.transcribed.connect(self._on_transcribed)
            self._worker.failed.connect(self._on_failed)
            self._worker.start()

    def _on_transcribed(self, text: str) -> None:
        self.mic_btn.setEnabled(True)
        self.mic_btn.setText("🎤  Start Push-to-Talk")
        if text:
            self.transcript_box.append(f"You: {text}")
            self.status_lbl.setText(f"Heard: “{text}”")
            self.command_submitted.emit(text)
        else:
            self.status_lbl.setText("No speech recognized.")

    def _on_failed(self, err: str) -> None:
        self.mic_btn.setEnabled(True)
        self.mic_btn.setText("🎤  Start Push-to-Talk")
        self.status_lbl.setText(f"Transcription error: {err}")


class TaskHistoryPage(QWidget):
    """Persistent task execution history and security audit log viewer."""

    retry_requested = Signal(str, str)

    def __init__(self, runtime: AgentRuntime, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.runtime = runtime

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        top = QHBoxLayout()
        title = QLabel("Task History & Audit Logs")
        title.setObjectName("PageTitle")
        top.addWidget(title)
        top.addStretch(1)
        refresh_btn = QPushButton("↻ Refresh")
        refresh_btn.clicked.connect(self.refresh)
        top.addWidget(refresh_btn)
        layout.addLayout(top)

        tabs = QTabWidget()

        # Tasks Tab
        tasks_tab = QWidget()
        t_layout = QVBoxLayout(tasks_tab)
        self.tasks_table = QTableWidget(0, 5)
        self.tasks_table.setHorizontalHeaderLabels(["Created", "Mode", "Status", "Goal", "Summary"])
        self.tasks_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tasks_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tasks_table.setAlternatingRowColors(True)
        self.tasks_table.itemSelectionChanged.connect(self._on_task_selected)
        t_layout.addWidget(self.tasks_table, 2)

        row_btns = QHBoxLayout()
        retry_btn = QPushButton("Retry Selected Task")
        retry_btn.setObjectName("PrimaryBtn")
        retry_btn.clicked.connect(self._retry_selected)
        row_btns.addWidget(retry_btn)
        row_btns.addStretch(1)
        t_layout.addLayout(row_btns)

        self.steps_view = QTextEdit()
        self.steps_view.setReadOnly(True)
        self.steps_view.setPlaceholderText("Select a task above to inspect its step-by-step execution log…")
        t_layout.addWidget(self.steps_view, 1)
        tabs.addTab(tasks_tab, "Execution History")

        # Audit Tab
        audit_tab = QWidget()
        a_layout = QVBoxLayout(audit_tab)
        self.audit_table = QTableWidget(0, 5)
        self.audit_table.setHorizontalHeaderLabels(["Time", "Category", "Action", "Risk", "Decision"])
        self.audit_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.audit_table.setAlternatingRowColors(True)
        a_layout.addWidget(self.audit_table)
        tabs.addTab(audit_tab, "Security Audit Log")

        layout.addWidget(tabs, 1)
        self._tasks_cache: list[dict] = []

    def refresh(self) -> None:
        self._tasks_cache = self.runtime.db.list_tasks(limit=100)
        self.tasks_table.setRowCount(len(self._tasks_cache))
        for r, task in enumerate(self._tasks_cache):
            self.tasks_table.setItem(r, 0, QTableWidgetItem(str(task["created_at"])[:19].replace("T", " ")))
            self.tasks_table.setItem(r, 1, QTableWidgetItem(str(task["agent_mode"])))
            self.tasks_table.setItem(r, 2, QTableWidgetItem(str(task["status"])))
            self.tasks_table.setItem(r, 3, QTableWidgetItem(str(task["goal"])[:80]))
            self.tasks_table.setItem(r, 4, QTableWidgetItem(str(task["result_summary"])[:90]))

        logs = self.runtime.audit.recent(limit=150)
        self.audit_table.setRowCount(len(logs))
        for r, entry in enumerate(logs):
            self.audit_table.setItem(r, 0, QTableWidgetItem(str(entry["created_at"])[:19].replace("T", " ")))
            self.audit_table.setItem(r, 1, QTableWidgetItem(str(entry["category"])))
            self.audit_table.setItem(r, 2, QTableWidgetItem(str(entry["action"])))
            self.audit_table.setItem(r, 3, QTableWidgetItem(str(entry["risk_level"])))
            self.audit_table.setItem(r, 4, QTableWidgetItem(str(entry["decision"])))

    def _on_task_selected(self) -> None:
        row = self.tasks_table.currentRow()
        if row < 0 or row >= len(self._tasks_cache):
            return
        task = self._tasks_cache[row]
        steps = self.runtime.db.get_task_steps(task["id"])
        lines = [f"Goal: {task['goal']}", f"Status: {task['status']}", ""]
        for s in steps:
            tool = f" [{s['tool_name']}]" if s["tool_name"] else ""
            lines.append(f"Step {s['step_index']} ({s['phase']}){tool} → {s['status']}: {s['observation']}")
        self.steps_view.setPlainText("\n".join(lines))

    def _retry_selected(self) -> None:
        row = self.tasks_table.currentRow()
        if row < 0 or row >= len(self._tasks_cache):
            return
        task = self._tasks_cache[row]
        self.retry_requested.emit(str(task["goal"]), str(task["agent_mode"]))


class SettingsPage(QWidget):
    """API configuration, encrypted vault, model selection, workspaces, and permissions."""

    settings_saved = Signal()

    def __init__(self, runtime: AgentRuntime, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self._test_worker: ConnectionTestWorker | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(16)

        title = QLabel("Settings & Security")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        # --- AI Provider Card ---
        ai_card = QFrame()
        ai_card.setObjectName("Card")
        ai_form = QFormLayout(ai_card)
        ai_form.setContentsMargins(18, 16, 18, 16)
        ai_form.setSpacing(10)

        ai_hdr = QLabel("API CONFIGURATION & MODEL SELECTION")
        ai_hdr.setObjectName("SectionTitle")
        ai_form.addRow(ai_hdr)

        self.provider_combo = QComboBox()
        self.provider_combo.addItems(["gemini", "openrouter", "openai", "anthropic", "ollama", "custom"])
        self.provider_combo.setCurrentText(runtime.settings.provider)
        self.provider_combo.currentTextChanged.connect(self._on_provider_changed)
        ai_form.addRow("Active Provider:", self.provider_combo)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self._populate_models(runtime.settings.provider)
        self.model_combo.setCurrentText(runtime.settings.model)
        ai_form.addRow("Model:", self.model_combo)

        self.api_key_input = QLineEdit()
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_input.setPlaceholderText("Enter API key to save in encrypted local vault (leave blank to keep existing)")
        ai_form.addRow("Provider API Key:", self.api_key_input)

        self.key_status_lbl = QLabel("")
        self.key_status_lbl.setStyleSheet("font-size: 11px; color: #94a3b8;")
        ai_form.addRow("Stored Key Status:", self.key_status_lbl)

        self.ollama_url_input = QLineEdit(runtime.settings.ollama_base_url)
        ai_form.addRow("Ollama Base URL:", self.ollama_url_input)

        self.custom_url_input = QLineEdit(runtime.settings.custom_api_base_url)
        self.custom_url_input.setPlaceholderText("https://api.groq.com/openai/v1")
        ai_form.addRow("Custom Endpoint URL:", self.custom_url_input)

        test_row = QHBoxLayout()
        self.test_btn = QPushButton("Test AI Connection")
        self.test_btn.clicked.connect(self._test_connection)
        test_row.addWidget(self.test_btn)
        self.test_result_lbl = QLabel("")
        self.test_result_lbl.setWordWrap(True)
        test_row.addWidget(self.test_result_lbl, 1)
        ai_form.addRow("", test_row)
        layout.addWidget(ai_card)

        # --- Security & Permissions Card ---
        sec_card = QFrame()
        sec_card.setObjectName("Card")
        sec_form = QFormLayout(sec_card)
        sec_form.setContentsMargins(18, 16, 18, 16)
        sec_form.setSpacing(10)

        sec_hdr = QLabel("SECURITY, PERMISSIONS & WORKSPACES")
        sec_hdr.setObjectName("SectionTitle")
        sec_form.addRow(sec_hdr)

        self.computer_perm_cb = QCheckBox("Allow desktop mouse & keyboard control")
        self.computer_perm_cb.setChecked(runtime.permissions.computer_control_enabled)
        sec_form.addRow(self.computer_perm_cb)

        self.confirm_cb = QCheckBox("Require confirmation before risky actions (deletes, installs, forms, closes)")
        self.confirm_cb.setChecked(runtime.permissions.require_confirmations)
        sec_form.addRow(self.confirm_cb)

        self.workspaces_input = QLineEdit(";".join(str(p) for p in runtime.workspace.allowed_roots))
        sec_form.addRow("Approved Workspaces (;):", self.workspaces_input)

        self.interval_spin = QDoubleSpinBox()
        self.interval_spin.setRange(0.2, 30.0)
        self.interval_spin.setSingleStep(0.5)
        self.interval_spin.setValue(runtime.settings.screenshot_interval_sec)
        sec_form.addRow("Screenshot Interval (s):", self.interval_spin)

        self.max_steps_spin = QSpinBox()
        self.max_steps_spin.setRange(1, 100)
        self.max_steps_spin.setValue(runtime.settings.max_steps)
        sec_form.addRow("Max Planner Steps:", self.max_steps_spin)
        layout.addWidget(sec_card)

        # --- System Diagnostics Card ---
        diag_card = QFrame()
        diag_card.setObjectName("Card")
        diag_l = QVBoxLayout(diag_card)
        diag_l.setContentsMargins(18, 16, 18, 16)
        diag_hdr = QLabel("DIAGNOSTICS")
        diag_hdr.setObjectName("SectionTitle")
        diag_l.addWidget(diag_hdr)
        diag_l.addWidget(QLabel(f"OCR: {runtime.ocr.status_message()}"))
        diag_l.addWidget(QLabel(f"Monitors detected: {len(runtime.computer.list_monitors())}"))
        diag_l.addWidget(QLabel(f"Registered tools: {len(runtime.registry.list_specs())}"))
        layout.addWidget(diag_card)

        save_row = QHBoxLayout()
        save_row.addStretch(1)
        save_btn = QPushButton("Save Settings")
        save_btn.setObjectName("PrimaryBtn")
        save_btn.setMinimumWidth(160)
        save_btn.clicked.connect(self._save)
        save_row.addWidget(save_btn)
        layout.addLayout(save_row)
        layout.addStretch(1)

        scroll.setWidget(inner)
        outer.addWidget(scroll)
        self._refresh_key_status(runtime.settings.provider)

    def _populate_models(self, provider: str) -> None:
        self.model_combo.clear()
        models = list(DEFAULT_MODELS.get(provider, ["default"]))
        if provider == "ollama":
            installed = self.runtime.llm.list_ollama_models()
            for m in installed:
                if m not in models:
                    models.insert(0, m)
        self.model_combo.addItems(models)

    def _on_provider_changed(self, provider: str) -> None:
        self._populate_models(provider)
        self._refresh_key_status(provider)

    def _secret_name_for(self, provider: str) -> str:
        return {
            "openai": "OPENAI_API_KEY",
            "gemini": "GEMINI_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
            "custom": "CUSTOM_API_KEY",
        }.get(provider, "")

    def _refresh_key_status(self, provider: str) -> None:
        if provider == "ollama":
            self.key_status_lbl.setText("No API key required (local Ollama server).")
            return
        name = self._secret_name_for(provider)
        val = self.runtime.vault.get_secret(name, env_fallback=name) if name else ""
        if val:
            self.key_status_lbl.setText(f"Configured: {self.runtime.vault.mask(val)} (encrypted)")
        else:
            self.key_status_lbl.setText("Not configured")

    def _save(self) -> None:
        provider = self.provider_combo.currentText()
        model = self.model_combo.currentText().strip()
        raw_key = self.api_key_input.text().strip()
        if raw_key:
            secret_name = self._secret_name_for(provider)
            if secret_name:
                self.runtime.vault.set_secret(secret_name, raw_key)
            self.api_key_input.clear()

        ws_list = [p.strip() for p in self.workspaces_input.text().split(";") if p.strip()]
        if ws_list:
            self.runtime.workspace.set_allowed_roots(ws_list)

        self.runtime.settings.provider = provider  # type: ignore[assignment]
        self.runtime.settings.model = model
        self.runtime.settings.ollama_base_url = self.ollama_url_input.text().strip()
        self.runtime.settings.custom_api_base_url = self.custom_url_input.text().strip()
        self.runtime.settings.screenshot_interval_sec = float(self.interval_spin.value())
        self.runtime.settings.max_steps = int(self.max_steps_spin.value())
        self.runtime.planner.max_steps = int(self.max_steps_spin.value())

        if self.computer_perm_cb.isChecked():
            self.runtime.permissions.grant_computer_control()
        else:
            self.runtime.permissions.revoke_computer_control()
        self.runtime.permissions.require_confirmations = self.confirm_cb.isChecked()

        save_env_override(
            {
                "SKYPILOT_PROVIDER": provider,
                "SKYPILOT_MODEL": model,
                "OLLAMA_BASE_URL": self.runtime.settings.ollama_base_url,
                "CUSTOM_API_BASE_URL": self.runtime.settings.custom_api_base_url,
                "SKYPILOT_ALLOWED_WORKSPACES": ";".join(ws_list),
                "SKYPILOT_REQUIRE_CONFIRMATIONS": "true" if self.confirm_cb.isChecked() else "false",
                "SKYPILOT_SCREENSHOT_INTERVAL_SEC": str(self.runtime.settings.screenshot_interval_sec),
                "SKYPILOT_MAX_STEPS": str(self.runtime.settings.max_steps),
            }
        )
        self._refresh_key_status(provider)
        self.settings_saved.emit()
        QMessageBox.information(self, "Settings Saved", "Configuration and security policies updated.")

    def _test_connection(self) -> None:
        self._save()
        self.test_btn.setEnabled(False)
        self.test_result_lbl.setText("Testing connection…")
        self._test_worker = ConnectionTestWorker(self.runtime)
        self._test_worker.completed.connect(self._on_test_done)
        self._test_worker.start()

    def _on_test_done(self, ok: bool, msg: str) -> None:
        self.test_btn.setEnabled(True)
        color = "#4ade80" if ok else "#f87171"
        self.test_result_lbl.setStyleSheet(f"color: {color}; font-size: 12px;")
        self.test_result_lbl.setText(msg)
