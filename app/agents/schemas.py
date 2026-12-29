"""Pydantic models for structured AI actions, observations, and execution plans."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class UIElement(BaseModel):
    """Represents a detected UI element on screen or in the browser DOM."""

    mark_id: int | None = Field(default=None, description="Sequential Set-of-Marks label ID (1..N).")
    kind: str = Field(default="element", description="button, input, menu, dialog, text, link, etc.")
    label: str = Field(default="")
    x: int = Field(default=0)
    y: int = Field(default=0)
    width: int = Field(default=0)
    height: int = Field(default=0)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    source: str = Field(default="vision", description="uia | vision | ocr | opencv | dom")

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.width // 2, self.y + self.height // 2)


class ScreenObservation(BaseModel):
    """Combined observation snapshot from screenshot capture, UIA, OCR, CV, and active window."""

    timestamp: str
    active_window: str = ""
    width: int = 0
    height: int = 0
    monitor_index: int = 1
    screenshot_path: str = ""
    annotated_screenshot_path: str = ""
    ocr_text: str = ""
    elements: list[UIElement] = Field(default_factory=list)
    vision_summary: str = ""
    source: str = "local"


class ActionStep(BaseModel):
    """A single structured tool action emitted by the planner/LLM."""

    thought: str = Field(default="", description="Brief explanation of why this action is taken.")
    tool: str = Field(..., description="Registered tool name, or 'finish' / 'ask_user'.")
    args: dict[str, Any] = Field(default_factory=dict)
    expected_outcome: str = Field(default="", description="What should change after executing this action.")
    status: Literal["planned", "executing", "done", "failed"] = "planned"


class ExecutionPlan(BaseModel):
    """High-level multi-step plan produced by the autonomous planner."""

    goal: str
    steps: list[str] = Field(default_factory=list)
    reasoning: str = ""


class VerificationResult(BaseModel):
    """Result of checking whether the last action succeeded."""

    succeeded: bool
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    explanation: str = ""
    should_replan: bool = False
    task_complete: bool = False
    final_summary: str = ""


class ToolResult(BaseModel):
    """Standardized return payload from any tool execution."""

    tool: str
    ok: bool
    output: Any = None
    error: str = ""
    screenshot_path: str = ""
