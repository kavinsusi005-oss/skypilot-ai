# SKYPILOT AI — Autonomous Desktop Computer Agent

A production-oriented **Windows 11 AI desktop assistant** built with **PySide6**, **PyAutoGUI**, **OpenCV**, **Playwright**, **PyWin32**, **SQLite**, **FastAPI/WebSockets**, and a configurable multi-provider LLM abstraction.

---

## Features

- **Desktop Control Engine (`app/computer/`)**: All 14 tools (`take_screenshot`, `click`, `double_click`, `right_click`, `move_mouse`, `scroll`, `type_text`, `press_key`, `hotkey`, `get_active_window`, `list_open_windows`, `switch_window`, `launch_application`, `close_application`) with Windows per-monitor DPI awareness and multi-monitor coordinate scaling.
- **Computer Vision Engine (`app/vision/`)**: `mss` capture, OpenCV UI contour detection (buttons, inputs, dialogs), optional Tesseract OCR word bounding boxes, visual change verification (`compute_image_diff`), observation caching, and Vision LLM support.
- **Browser Agent (`app/browser/`)**: Playwright DOM-first browsing with accessibility snapshots, semantic role/text clicking, form filling, tab management, downloads into approved workspaces, error detection, and confirmation gates before sensitive actions (purchases, form submissions).
- **Coding Agent (`app/coding/`)**: Workspace-isolated scaffolding (`python`, `html`, `java`, `c`, `cpp`, `javascript`), file read/write with unified diff preview, terminal execution with risk assessment, dependency installs with confirmation, compiler/runtime error detection, and `pytest` runner.
- **Voice Assistant (`app/voice/`)**: Push-to-talk audio recording (`sounddevice`), Whisper API or SpeechRecognition transcription, optional wake-word prefix stripping (never records continuously without opt-in), and interruptible offline Windows SAPI5 TTS (`pyttsx3`).
- **Autonomous Task Planner (`app/planner/`)**: Real `OBSERVE → PLAN → ACT → VERIFY → REPLAN` loop with pause, resume, cancel, retry, SQLite step logs, and live GUI/WebSocket event streaming.
- **Security & Permissions (`app/security/`)**: Fernet encrypted local credential vault (wrapped with Windows DPAPI when available), strict `WorkspaceGuard` path isolation, risk-tiered `PermissionManager`, Emergency STOP (`Ctrl+Shift+Esc`), revocable computer control toggle, and secret-redacting `AuditLogger`.
- **Windows 11 Dark GUI (`app/ui/`)**: Fluent-inspired PySide6 desktop interface with sidebar navigation, chat bubbles, live screenshot preview, execution timeline, tool activity log, task history & audit tabs, voice assistant view, and settings dashboard.
- **Optional Local Backend (`app/server/`)**: FastAPI + WebSocket server (`/health`, `/tasks`, `/audit`, `/stop`, `/ws`).

---

## Project Architecture

```text
skypilot-ai/
├── main.py
├── requirements.txt
├── pyproject.toml
├── .env.example
├── skypilot.spec
├── build_exe.ps1
├── README.md
├── app/
│   ├── agents/       # Pydantic schemas, multi-provider LLMClient, ToolRegistry
│   ├── browser/      # Playwright DOM-first browser agent
│   ├── coding/       # Workspace-sandboxed coding agent
│   ├── computer/     # ScreenCapture, WindowsManager (PyWin32), DesktopController
│   ├── config/       # AppSettings and .env persistence
│   ├── database/     # Thread-safe SQLite storage (WAL mode)
│   ├── memory/       # Conversation history & observation cache
│   ├── planner/      # OBSERVE->PLAN->ACT->VERIFY->REPLAN engine & runtime factory
│   ├── security/     # CredentialVault, WorkspaceGuard, PermissionManager, AuditLogger
│   ├── server/       # Optional FastAPI + WebSocket API
│   ├── ui/           # PySide6 dark Fluent GUI, workers, widgets, pages
│   ├── utils/        # Structured JSON logging, retries, async runner
│   ├── vision/       # OCR (Tesseract), OpenCV UI detector & diffing, ScreenObserver
│   └── voice/        # Push-to-talk STT & interruptible TTS
└── tests/
    ├── test_computer.py
    ├── test_browser.py
    ├── test_planner.py
    └── test_security.py
```

---

## Windows 11 Installation

1. **Ensure Python 3.12+** is installed (tested on Python 3.13).
2. **Create and activate a virtual environment:**
   ```powershell
   cd "D:\Mini Proj\skypilot-ai"
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
3. **Install Python dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```
4. **Install Playwright Chromium browser (required for Browser Agent):**
   ```powershell
   python -m playwright install chromium
   ```
5. **(Optional) Install Tesseract-OCR for offline OCR:**
   Download the Windows installer from https://github.com/UB-Mannheim/tesseract/wiki and install to `C:\Program Files\Tesseract-OCR\tesseract.exe` (auto-detected) or set `TESSERACT_CMD` in `.env`.

---

## Configuration & API Setup

1. Copy `.env.example` to `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Launch SKYPILOT AI:
   ```powershell
   .\.venv\Scripts\python.exe main.py
   ```
3. Open **Settings** in the sidebar:
   - Choose a provider: `openai`, `gemini`, `anthropic`, `ollama` (local), or `custom` (Groq, OpenRouter, LM Studio, DeepSeek, vLLM).
   - Select or type a vision-capable model (e.g., `gpt-4o-mini`, `gemini-2.5-flash`, `claude-sonnet-4-20250514`, or `llama3.2-vision`).
   - Enter your API key and click **Save Settings** — keys are encrypted in `data/credentials.vault` (DPAPI-protected on Windows).
   - Click **Test AI Connection** to verify connectivity.
   - Configure approved workspace directories (semicolon-separated) and permission rules.

> **Never commit `.env`, `data/`, or `*.vault` files to Git.**

### Optional Local FastAPI + WebSocket Server

Set `SKYPILOT_API_ENABLED=true` in `.env` to start the local backend at `http://127.0.0.1:8765` with endpoints:
- `GET /health`
- `GET /tasks`
- `POST /tasks`
- `GET /audit`
- `POST /stop`
- `WS /ws` (streams real-time planner events and accepts `{"command": "pause"|"resume"|"stop"}`)

---

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

---

## Building a Windows Executable (.exe)

Install PyInstaller and run the build script:

```powershell
.\.venv\Scripts\pip.exe install pyinstaller
.\build_exe.ps1
```

The standalone bundle is produced at `dist\SKYPILOT-AI\SKYPILOT-AI.exe`.

---

## Example Workflows

1. **Coding Agent**: Switch to *Coding Agent* and run:
   > *"Create a Python project called calculator, write a CLI calculator program, and run it."*
   The planner scaffolds the folder in your approved workspace, writes code, executes it, verifies output, and reports completion.
2. **Browser Agent**: Switch to *Browser Agent* and run:
   > *"Search the web for PySide6 documentation, open the first result, and extract the main headings."*
   Uses Playwright DOM accessibility locators (not blind coordinate clicks).
3. **Computer Agent**: Switch to *Computer Agent* and run:
   > *"Take a screenshot, inspect the active window, and open Notepad."*
   Observes desktop, logs tool activity, and updates the live preview panel.
4. **Emergency Stop**: Click the red **EMERGENCY STOP** button in the sidebar or press `Ctrl+Shift+Esc` anytime to halt all actions immediately.

---

## Security Policy

- API keys are never hardcoded or logged (audit logs redact secret fields automatically).
- Destructive system commands (`format`, `diskpart`, `bcdedit`, registry deletes, shutdown) are hard-blocked.
- High-risk operations (`delete_file`, `close_application`, `submit_form`, `purchase`, `install_dependency`, package installs) require explicit user confirmation.
- File access and coding commands are strictly confined to approved workspaces via `WorkspaceGuard`.
- Passwords, MFA, and access controls are never bypassed.
