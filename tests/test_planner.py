"""Tests for AutonomousPlanner OBSERVE -> PLAN -> ACT -> VERIFY -> REPLAN loop and CodingAgent."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.agents.llm_client import extract_json_object
from app.agents.registry import ToolRegistry
from app.coding.agent import CodingAgent
from app.computer.controller import DesktopController
from app.database.db import Database
from app.memory.store import MemoryStore
from app.planner.engine import AutonomousPlanner
from app.security.audit import AuditLogger
from app.security.permissions import PermissionManager
from app.security.workspace import WorkspaceGuard
from app.vision.observer import ScreenObserver
from app.vision.ocr import OCREngine


class FakeLLM:
    """Deterministic fake LLM returning a sequence of JSON decisions."""

    def __init__(self, responses: list[dict]) -> None:
        self._responses = list(responses)

    def active_provider(self) -> str:
        return "fake"

    def is_configured(self) -> bool:
        return True

    async def chat_json(self, messages, *, system_prompt="", image_bytes=None, temperature=0.1):
        assert self._responses, "FakeLLM ran out of scripted responses"
        return self._responses.pop(0)


def test_extract_json_object_handles_markdown_fences() -> None:
    raw = 'Here is the plan:\n```json\n{"goal": "demo", "steps": ["a", "b"]}\n```'
    parsed = extract_json_object(raw)
    assert parsed["goal"] == "demo"
    assert parsed["steps"] == ["a", "b"]


@pytest.mark.asyncio
async def test_planner_executes_coding_task_and_verifies(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    memory = MemoryStore(db)
    audit = AuditLogger(db)
    ws = WorkspaceGuard([tmp_path / "ws"])
    perms = PermissionManager(audit=audit, require_confirmations=False)
    coding = CodingAgent(workspace=ws, permissions=perms)
    computer = DesktopController(permissions=perms, screenshots_dir=tmp_path / "shots")
    observer = ScreenObserver(controller=computer, ocr=OCREngine())

    registry = ToolRegistry()
    registry.register("create_project", "coding", "Create project", coding.create_project)
    registry.register("write_file", "coding", "Write file", coding.write_file)
    registry.register("run_command", "coding", "Run command", coding.run_command)

    llm = FakeLLM(
        [
            # PLAN
            {"goal": "Create calc project", "reasoning": "Scaffold then run", "steps": ["Create project", "Write calc", "Run"]},
            # ACT 1
            {"thought": "Create calculator project", "tool": "create_project", "args": {"name": "calc", "template": "python"}},
            # VERIFY 1
            {"succeeded": True, "confidence": 0.95, "explanation": "Project created", "should_replan": False, "task_complete": False},
            # ACT 2
            {"thought": "Run main.py", "tool": "run_command", "args": {"command": "python main.py", "cwd": "calc"}},
            # VERIFY 2
            {"succeeded": True, "confidence": 0.95, "explanation": "Output printed cleanly", "should_replan": False, "task_complete": True, "final_summary": "Created and ran calc project."},
        ]
    )

    planner = AutonomousPlanner(
        llm=llm,  # type: ignore[arg-type]
        registry=registry,
        observer=observer,
        permissions=perms,
        db=db,
        memory=memory,
        max_steps=5,
    )

    events: list[dict] = []
    result = await planner.run_task(
        "Create a python project called calc and run it",
        agent_mode="coding",
        on_event=events.append,
    )

    assert result["status"] == "completed"
    assert (tmp_path / "ws" / "calc" / "main.py").exists()
    phases = [e["phase"] for e in events if e["type"] == "phase"]
    assert "OBSERVE" in phases and "PLAN" in phases and "ACT" in phases and "VERIFY" in phases
    assert len(db.list_tasks()) == 1


@pytest.mark.asyncio
async def test_planner_reports_unconfigured_provider_clearly(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    memory = MemoryStore(db)
    perms = PermissionManager()
    computer = DesktopController(permissions=perms, screenshots_dir=tmp_path / "shots")
    observer = ScreenObserver(controller=computer, ocr=OCREngine())

    class UnconfiguredLLM:
        def active_provider(self) -> str:
            return "openai"

        def is_configured(self) -> bool:
            return False

    planner = AutonomousPlanner(
        llm=UnconfiguredLLM(),  # type: ignore[arg-type]
        registry=ToolRegistry(),
        observer=observer,
        permissions=perms,
        db=db,
        memory=memory,
    )
    res = await planner.run_task("Open notepad", agent_mode="computer")
    assert res["status"] == "failed"
    assert "not configured" in res["summary"].lower()
