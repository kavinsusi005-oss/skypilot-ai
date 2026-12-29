"""SKYPILOT AI — Entry point for the Windows 11 autonomous desktop computer agent."""

from __future__ import annotations

import logging
import sys
import threading

from app.computer.screen import enable_dpi_awareness
from app.config.settings import get_settings
from app.planner.task_manager import build_runtime
from app.utils.logging_setup import setup_logging


def _start_optional_api_server(runtime) -> None:  # type: ignore[no-untyped-def]
    if not runtime.settings.api_enabled:
        return
    try:
        import uvicorn

        from app.server.api import create_api_app

        api_app = create_api_app(runtime)
        cfg = uvicorn.Config(
            api_app,
            host=runtime.settings.api_host,
            port=runtime.settings.api_port,
            log_level="warning",
        )
        server = uvicorn.Server(cfg)
        thread = threading.Thread(target=server.run, name="skypilot-api", daemon=True)
        thread.start()
        logging.getLogger("skypilot").info(
            "Local FastAPI/WebSocket server started at http://%s:%d",
            runtime.settings.api_host,
            runtime.settings.api_port,
        )
    except Exception as exc:
        logging.getLogger("skypilot").warning("Could not start optional API server: %s", exc)


def main() -> int:
    enable_dpi_awareness()
    settings = get_settings()
    logger = setup_logging(settings.logs_dir, settings.log_level)
    logger.info("Starting %s v%s", settings.app_name, settings.version)

    runtime = build_runtime(settings)
    _start_optional_api_server(runtime)

    from PySide6.QtWidgets import QApplication

    from app.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(settings.app_name)
    app.setApplicationVersion(settings.version)

    window = MainWindow(runtime)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
