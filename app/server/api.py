"""Optional local FastAPI server exposing health, tasks, audit logs, and WebSocket events."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from app.planner.task_manager import AgentRuntime


class TaskRequest(BaseModel):
    goal: str
    agent_mode: str = "computer"


def create_api_app(runtime: AgentRuntime) -> FastAPI:
    app = FastAPI(title="SKYPILOT AI Local API", version=runtime.settings.version)
    clients: set[WebSocket] = set()

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "app": runtime.settings.app_name,
            "provider": runtime.settings.provider,
            "model": runtime.settings.model,
            "provider_configured": runtime.llm.is_configured(),
            "computer_control_enabled": runtime.permissions.computer_control_enabled,
            "emergency_stop": runtime.permissions.is_stopped,
        }

    @app.get("/tasks")
    async def list_tasks(limit: int = 50) -> list[dict[str, Any]]:
        return runtime.db.list_tasks(limit=limit)

    @app.get("/audit")
    async def list_audit(limit: int = 100) -> list[dict[str, Any]]:
        return runtime.audit.recent(limit=limit)

    @app.post("/stop")
    async def emergency_stop() -> dict[str, str]:
        runtime.permissions.trigger_emergency_stop()
        runtime.planner.request_cancel()
        return {"status": "stopped"}

    @app.post("/tasks")
    async def submit_task(req: TaskRequest) -> dict[str, Any]:
        loop = asyncio.get_running_loop()

        def _on_event(evt: dict[str, Any]) -> None:
            payload = json.dumps(evt)
            for ws in list(clients):
                asyncio.run_coroutine_threadsafe(ws.send_text(payload), loop)

        return await runtime.planner.run_task(req.goal, agent_mode=req.agent_mode, on_event=_on_event)

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        clients.add(ws)
        try:
            while True:
                raw = await ws.receive_text()
                msg = json.loads(raw)
                cmd = msg.get("command")
                if cmd == "stop":
                    runtime.permissions.trigger_emergency_stop()
                    runtime.planner.request_cancel()
                    await ws.send_text(json.dumps({"type": "status", "status": "stopped"}))
                elif cmd == "pause":
                    runtime.planner.pause()
                    await ws.send_text(json.dumps({"type": "status", "status": "paused"}))
                elif cmd == "resume":
                    runtime.planner.resume()
                    await ws.send_text(json.dumps({"type": "status", "status": "running"}))
        except WebSocketDisconnect:
            clients.discard(ws)

    return app
