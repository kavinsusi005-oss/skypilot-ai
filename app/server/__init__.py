"""Optional local FastAPI + WebSocket backend for real-time agent events."""

from app.server.api import create_api_app

__all__ = ["create_api_app"]
