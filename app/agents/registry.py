"""Central tool registry exposing computer, vision, browser, and coding tools to the planner."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.agents.schemas import ToolResult


@dataclass
class ToolSpec:
    name: str
    category: str
    description: str
    parameters: dict[str, str]
    handler: Callable[..., Any]


class ToolRegistry:
    """Registers and dispatches typed tools with error handling."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(
        self,
        name: str,
        category: str,
        description: str,
        handler: Callable[..., Any],
        parameters: dict[str, str] | None = None,
    ) -> None:
        self._tools[name] = ToolSpec(
            name=name,
            category=category,
            description=description,
            parameters=parameters or {},
            handler=handler,
        )

    def has(self, name: str) -> bool:
        return name in self._tools

    def list_specs(self, categories: set[str] | None = None) -> list[ToolSpec]:
        specs = list(self._tools.values())
        if categories:
            specs = [s for s in specs if s.category in categories]
        return sorted(specs, key=lambda s: (s.category, s.name))

    def format_for_prompt(self, categories: set[str] | None = None) -> str:
        lines: list[str] = []
        for spec in self.list_specs(categories):
            params = ", ".join(f"{k}: {v}" for k, v in spec.parameters.items())
            lines.append(f"- {spec.name}({params}) [{spec.category}]: {spec.description}")
        return "\n".join(lines)

    async def execute(self, name: str, args: dict[str, Any] | None = None) -> ToolResult:
        spec = self._tools.get(name)
        if spec is None:
            return ToolResult(tool=name, ok=False, error=f"Unknown tool: '{name}'")
        payload = args or {}
        try:
            result = spec.handler(**payload)
            if inspect.isawaitable(result):
                result = await result
            screenshot_path = ""
            if isinstance(result, dict):
                screenshot_path = str(result.get("screenshot_path", ""))
            return ToolResult(tool=name, ok=True, output=result, screenshot_path=screenshot_path)
        except Exception as exc:
            return ToolResult(tool=name, ok=False, error=f"{type(exc).__name__}: {exc}")
