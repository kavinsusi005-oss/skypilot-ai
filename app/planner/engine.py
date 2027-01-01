"""Autonomous agent loop: OBSERVE -> PLAN -> ACT -> VERIFY -> REPLAN.

Upgraded with:
- Live annotated Set-of-Marks screenshots sent directly to Vision-capable LLMs.
- Windows UI Automation element marks (`click_mark`, `type_into_mark`, `click_element_name`)
  so even text-only local models (e.g., llama3.2) accurately control real desktop apps.
- Action target crosshair overlays emitted to the GUI preview after every click/input.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from app.agents.llm_client import LLMClient, LLMError
from app.agents.registry import ToolRegistry
from app.agents.schemas import ActionStep, ExecutionPlan, ScreenObservation, VerificationResult
from app.database.db import Database
from app.memory.store import MemoryStore
from app.security.permissions import PermissionDeniedError, PermissionManager
from app.vision.analyzer import compute_image_diff
from app.vision.observer import ScreenObserver

logger = logging.getLogger("skypilot.planner")

PlannerEventCallback = Callable[[dict[str, Any]], None]

_PLAN_SYSTEM_PROMPT = """You are SKYPILOT AI, an autonomous Windows 11 desktop agent planner.
Given a user goal, current screen state (and numbered Set-of-Marks UI elements), produce a concise, practical step-by-step plan.
Respond with strictly valid JSON:
{
  "goal": "short goal statement",
  "reasoning": "brief strategy",
  "steps": ["step 1", "step 2", "step 3"]
}
Never plan actions that bypass passwords, MFA, or access controls."""

_ACT_SYSTEM_PROMPT = """You are SKYPILOT AI acting inside an OBSERVE -> PLAN -> ACT -> VERIFY -> REPLAN loop.
You see the active window, numbered Set-of-Marks UI elements `[mark_id] kind "label" @(x,y)` (and the live annotated screenshot when using a vision model).
Choose the SINGLE best next tool call to advance the goal, OR tool="finish" when complete, OR tool="ask_user" if blocked.
Respond with strictly valid JSON:
{
  "thought": "brief explanation of what you see and why you chose this action",
  "tool": "exact_tool_name | finish | ask_user",
  "args": { },
  "expected_outcome": "what should change on screen after this step"
}
CRITICAL RULES:
- For desktop buttons/inputs, PREFER `click_mark(mark_id)`, `type_into_mark(mark_id, text, press_enter)`, or `click_element_name(name)` over guessing raw pixel coordinates!
- For websites, PREFER Playwright DOM tools (`open_url`, `search_web`, `click_element`, `fill_form`, `extract_text`).
- For code/projects, PREFER coding tools (`create_project`, `write_file`, `run_command`, `run_tests`).
- Never attempt to bypass logins, MFA, or security controls."""

_VERIFY_SYSTEM_PROMPT = """You verify whether the last desktop/browser/coding action succeeded.
Respond with strictly valid JSON:
{
  "succeeded": true,
  "confidence": 0.85,
  "explanation": "what happened based on tool output and updated screen state",
  "should_replan": false,
  "task_complete": false,
  "final_summary": ""
}"""


def _format_marks(obs: ScreenObservation, limit: int = 35) -> str:
    if not obs.elements:
        return "(no interactive elements detected)"
    lines: list[str] = []
    for el in obs.elements[:limit]:
        mid = f"[{el.mark_id}]" if el.mark_id is not None else "[-]"
        lbl = f' "{el.label}"' if el.label else ""
        cx, cy = el.center
        lines.append(f"{mid} {el.kind}{lbl} @({cx},{cy}) [{el.source}]")
    return "\n".join(lines)


class AutonomousPlanner:
    """Executes multi-step autonomous tasks with live observation, SoM marks, vision, verification, pause, and stop."""

    def __init__(
        self,
        *,
        llm: LLMClient,
        registry: ToolRegistry,
        observer: ScreenObserver,
        permissions: PermissionManager,
        db: Database,
        memory: MemoryStore,
        max_steps: int = 20,
    ) -> None:
        self.llm = llm
        self.registry = registry
        self.observer = observer
        self.permissions = permissions
        self.db = db
        self.memory = memory
        self.max_steps = max_steps
        self._cancel_event = threading.Event()
        self._current_task_id: str | None = None

    @property
    def current_task_id(self) -> str | None:
        return self._current_task_id

    def request_cancel(self) -> None:
        self._cancel_event.set()
        self.permissions.resume()

    def pause(self) -> None:
        self.permissions.pause()

    def resume(self) -> None:
        self.permissions.resume()

    def _emit(self, cb: PlannerEventCallback | None, event_type: str, **payload: Any) -> None:
        if cb is not None:
            try:
                cb({"type": event_type, "task_id": self._current_task_id, **payload})
            except Exception as exc:
                logger.debug("Event callback error: %s", exc)

    def _categories_for_mode(self, mode: str) -> set[str] | None:
        m = mode.lower()
        if m == "browser":
            return {"browser", "vision"}
        if m == "coding":
            return {"coding"}
        if m == "computer":
            return {"computer", "vision", "coding", "browser"}
        return None

    def _check_interrupted(self) -> None:
        if self._cancel_event.is_set() or self.permissions.is_stopped:
            raise PermissionDeniedError("Task cancelled by user.")
        self.permissions.wait_if_paused()

    def _vision_image(self, agent_mode: str) -> bytes | None:
        if agent_mode == "coding":
            return None
        supports = getattr(self.llm, "supports_vision", None)
        if callable(supports) and supports():
            return self.observer.last_annotated_bytes
        return None

    @staticmethod
    def _best_preview_path(obs: ScreenObservation) -> str:
        return obs.annotated_screenshot_path or obs.screenshot_path

    async def handle_message(
        self,
        user_text: str,
        *,
        agent_mode: str = "computer",
        conversation_id: str | None = None,
        attached_file_context: str = "",
        preferred_language: str = "auto",
        on_event: PlannerEventCallback | None = None,
    ) -> dict[str, Any]:
        """Smart Mark-XXXIX-OR style entry point.

        Routes greetings/Q&A directly to an instant LLM reply, single-step commands
        straight to one tool, and true multi-step goals to the full autonomous loop.
        """
        from app.planner.router import route_message

        conv_id = self.memory.ensure_conversation(conversation_id, title=user_text[:60], agent_mode=agent_mode)
        history = self.memory.get_history_for_llm(conv_id, max_messages=10)

        self._emit(on_event, "phase", phase="THINKING", message="Understanding your request…")
        decision = await route_message(
            self.llm,
            user_text,
            history=history,
            active_mode=agent_mode,
            attached_file_context=attached_file_context,
            preferred_language=preferred_language,
        )
        route_mode = str(decision.get("mode", "reply")).lower()

        # 1. Instant direct reply (NO screenshot, NO self-clicking!)
        if route_mode == "reply":
            reply = str(decision.get("reply") or "I'm ready to help.").strip()
            self.memory.record_message(conv_id, "user", user_text, {"route": "reply"})
            self.memory.record_message(conv_id, "assistant", reply, {"route": "reply"})
            self._emit(on_event, "done", status="replied", summary=reply, conversation_id=conv_id)
            return {"conversation_id": conv_id, "status": "replied", "summary": reply, "route": "reply"}

        # 2. Instant single-step tool execution
        if route_mode == "tool":
            tool_name = str(decision.get("tool", "")).strip()
            args = decision.get("args", {}) if isinstance(decision.get("args"), dict) else {}
            task_id = self.db.create_task(goal=user_text, agent_mode=agent_mode, conversation_id=conv_id)
            self._current_task_id = task_id
            self.db.update_task(task_id, status="running")
            self.memory.record_message(conv_id, "user", user_text, {"task_id": task_id, "route": "tool"})

            self._emit(on_event, "phase", phase="ACT", message=f"Running {tool_name}…")
            self._emit(on_event, "tool_call", step=1, tool=tool_name, args=args)
            res = await self.registry.execute(tool_name, args)
            self._emit(
                on_event,
                "tool_result",
                step=1,
                tool=tool_name,
                ok=res.ok,
                output=_preview_output(res.output),
                error=res.error,
            )
            if res.screenshot_path:
                self._emit(on_event, "screenshot", path=res.screenshot_path)

            if res.ok:
                summary = _format_direct_tool_reply(tool_name, res.output)
                status = "completed"
            else:
                summary = f"Couldn't run {tool_name}: {res.error}"
                status = "failed"

            self.db.add_task_step(task_id, 1, "DIRECT_TOOL", tool_name=tool_name, args=args, observation=summary, status="ok" if res.ok else "failed")
            self.db.update_task(task_id, status=status, result_summary=summary, error_message=res.error)
            self.memory.record_message(conv_id, "assistant", summary, {"task_id": task_id, "route": "tool", "status": status})
            self._emit(on_event, "done", status=status, summary=summary, conversation_id=conv_id)
            self._current_task_id = None
            return {"task_id": task_id, "conversation_id": conv_id, "status": status, "summary": summary, "route": "tool"}

        # 3. Complex multi-step autonomous task
        goal = str(decision.get("goal") or user_text)
        target_mode = str(decision.get("agent_mode") or agent_mode)
        if target_mode not in ("computer", "browser", "coding"):
            target_mode = agent_mode
        return await self.run_task(goal, agent_mode=target_mode, conversation_id=conv_id, on_event=on_event)

    async def run_task(
        self,
        goal: str,
        *,
        agent_mode: str = "computer",
        conversation_id: str | None = None,
        on_event: PlannerEventCallback | None = None,
        max_steps: int | None = None,
    ) -> dict[str, Any]:
        self._cancel_event.clear()
        limit = max_steps or self.max_steps
        conv_id = self.memory.ensure_conversation(conversation_id, title=goal[:60], agent_mode=agent_mode)
        task_id = self.db.create_task(goal=goal, agent_mode=agent_mode, conversation_id=conv_id)
        self._current_task_id = task_id
        self.db.update_task(task_id, status="running")
        self.memory.record_message(conv_id, "user", goal, {"task_id": task_id, "agent_mode": agent_mode})

        if not self.llm.is_configured():
            msg = (
                f"AI provider '{self.llm.active_provider()}' is not configured yet. "
                "Open Settings → API Configuration to add your API key (or select a local Ollama model), "
                "then retry this task."
            )
            self.db.update_task(task_id, status="failed", error_message=msg, result_summary=msg)
            self.memory.record_message(conv_id, "assistant", msg, {"task_id": task_id, "status": "unconfigured"})
            self._emit(on_event, "error", message=msg)
            self._emit(on_event, "done", status="failed", summary=msg, conversation_id=conv_id)
            return {"task_id": task_id, "conversation_id": conv_id, "status": "failed", "summary": msg}

        categories = self._categories_for_mode(agent_mode)
        tools_prompt = self.registry.format_for_prompt(categories)
        history: list[dict[str, Any]] = []
        plan: ExecutionPlan | None = None
        final_summary = ""
        status = "completed"
        error_message = ""

        try:
            # --- 1. OBSERVE (with Windows UIA + Set-of-Marks!) ---
            self._check_interrupted()
            vision_on = bool(callable(getattr(self.llm, "supports_vision", None)) and self.llm.supports_vision())
            self._emit(
                on_event,
                "phase",
                phase="OBSERVE",
                message=f"Inspecting desktop with UI Automation + Set-of-Marks ({'vision' if vision_on else 'structured UI'})…",
            )
            obs = await self._safe_observe(agent_mode=agent_mode, use_vision=vision_on)
            preview = self._best_preview_path(obs)
            if preview:
                self._emit(on_event, "screenshot", path=preview)

            # --- 2. PLAN ---
            self._check_interrupted()
            self._emit(on_event, "phase", phase="PLAN", message="Generating execution plan…")
            plan = await self._create_plan(goal, obs, tools_prompt, image_bytes=self._vision_image(agent_mode))
            self.db.update_task(task_id, plan=plan.steps)
            self.db.add_task_step(
                task_id, 0, "PLAN", observation=plan.reasoning or " | ".join(plan.steps), status="ok"
            )
            self._emit(on_event, "plan", goal=plan.goal, steps=plan.steps, reasoning=plan.reasoning)

            # --- 3. Loop: ACT -> VERIFY -> REPLAN ---
            for step_idx in range(1, limit + 1):
                self._check_interrupted()
                self._emit(on_event, "phase", phase="ACT", step=step_idx, message=f"Deciding step {step_idx}/{limit}…")

                action = await self._next_action(
                    goal, plan, obs, history, tools_prompt, image_bytes=self._vision_image(agent_mode)
                )
                self._emit(on_event, "thought", step=step_idx, thought=action.thought, tool=action.tool, args=action.args)

                if action.tool == "finish":
                    final_summary = str(action.args.get("summary") or action.thought or "Task completed.")
                    self.db.add_task_step(task_id, step_idx, "FINISH", tool_name="finish", observation=final_summary, status="ok")
                    break

                if action.tool == "ask_user":
                    final_summary = str(action.args.get("question") or action.thought or "User input required.")
                    status = "waiting_user"
                    self.db.add_task_step(task_id, step_idx, "ASK_USER", tool_name="ask_user", observation=final_summary, status="paused")
                    break

                before_img = self.observer.last_image
                self._emit(on_event, "tool_call", step=step_idx, tool=action.tool, args=action.args)
                result = await self.registry.execute(action.tool, action.args)

                # Show live target crosshair overlay when the agent clicks/types at coordinates
                if result.ok and isinstance(result.output, dict) and "x" in result.output and "y" in result.output:
                    label = str(result.output.get("label") or action.tool)
                    overlay_path = self.observer.render_action_overlay(
                        int(result.output["x"]), int(result.output["y"]), label=label
                    )
                    if overlay_path:
                        self._emit(on_event, "screenshot", path=overlay_path)

                self._emit(
                    on_event,
                    "tool_result",
                    step=step_idx,
                    tool=action.tool,
                    ok=result.ok,
                    output=_preview_output(result.output),
                    error=result.error,
                )

                # --- 4. VERIFY ---
                self._check_interrupted()
                self._emit(on_event, "phase", phase="VERIFY", step=step_idx, message="Verifying action outcome…")
                await asyncio.sleep(0.35)
                obs = await self._safe_observe(agent_mode=agent_mode, use_vision=False)
                preview = result.screenshot_path or self._best_preview_path(obs)
                if preview:
                    self._emit(on_event, "screenshot", path=preview)

                screen_diff = 0.0
                if before_img is not None and self.observer.last_image is not None:
                    screen_diff = compute_image_diff(before_img, self.observer.last_image)

                verification = await self._verify_step(
                    goal,
                    action,
                    result.model_dump(),
                    obs,
                    screen_diff,
                    image_bytes=self._vision_image(agent_mode),
                )
                self.db.add_task_step(
                    task_id,
                    step_idx,
                    "ACT+VERIFY",
                    tool_name=action.tool,
                    args=action.args,
                    observation=f"{verification.explanation} (diff={screen_diff:.3f})",
                    status="ok" if result.ok and verification.succeeded else "failed",
                    screenshot_path=preview,
                )
                self._emit(
                    on_event,
                    "verify",
                    step=step_idx,
                    succeeded=verification.succeeded,
                    explanation=verification.explanation,
                    screen_diff=round(screen_diff, 4),
                )

                history.append(
                    {
                        "step": step_idx,
                        "action": action.model_dump(),
                        "result_ok": result.ok,
                        "result_output": _preview_output(result.output, 800),
                        "result_error": result.error,
                        "verification": verification.model_dump(),
                        "screen_diff": round(screen_diff, 4),
                    }
                )

                if verification.task_complete:
                    final_summary = verification.final_summary or verification.explanation or "Task completed."
                    break

                # --- 5. REPLAN ---
                if verification.should_replan or not result.ok:
                    self._check_interrupted()
                    self._emit(on_event, "phase", phase="REPLAN", step=step_idx, message="Adjusting plan after feedback…")
                    plan = await self._replan(goal, plan, obs, history, tools_prompt)
                    self.db.update_task(task_id, plan=plan.steps)
                    self._emit(on_event, "plan", goal=plan.goal, steps=plan.steps, reasoning=plan.reasoning)
            else:
                final_summary = f"Reached maximum step limit ({limit}). Review the execution timeline for progress."
                status = "completed_partial"

        except PermissionDeniedError as exc:
            status = "cancelled"
            error_message = str(exc)
            final_summary = f"Stopped: {exc}"
            self._emit(on_event, "error", message=final_summary)
        except LLMError as exc:
            status = "failed"
            error_message = str(exc)
            final_summary = f"AI provider error: {exc}"
            self._emit(on_event, "error", message=final_summary)
        except Exception as exc:
            status = "failed"
            error_message = f"{type(exc).__name__}: {exc}"
            final_summary = f"Task failed: {error_message}"
            logger.exception("Unhandled planner error")
            self._emit(on_event, "error", message=final_summary)

        self.db.update_task(task_id, status=status, result_summary=final_summary, error_message=error_message)
        self.memory.record_message(conv_id, "assistant", final_summary, {"task_id": task_id, "status": status})
        self._emit(on_event, "done", status=status, summary=final_summary, conversation_id=conv_id)
        self._current_task_id = None
        return {
            "task_id": task_id,
            "conversation_id": conv_id,
            "status": status,
            "summary": final_summary,
            "plan": plan.steps if plan else [],
        }

    async def _safe_observe(self, *, agent_mode: str, use_vision: bool) -> ScreenObservation:
        if agent_mode == "coding":
            return ScreenObservation(
                timestamp=datetime.now(timezone.utc).isoformat(),
                active_window="Coding Workspace",
                source="coding",
            )
        try:
            return await self.observer.observe(use_vision_llm=use_vision, use_uia=True, save=True)
        except Exception as exc:
            logger.warning("Screen observation failed: %s", exc)
            return ScreenObservation(
                timestamp=datetime.now(timezone.utc).isoformat(),
                vision_summary=f"Observation unavailable: {exc}",
                source="unavailable",
            )

    async def _create_plan(
        self,
        goal: str,
        obs: ScreenObservation,
        tools_prompt: str,
        *,
        image_bytes: bytes | None = None,
    ) -> ExecutionPlan:
        user_msg = (
            f"GOAL: {goal}\n"
            f"ACTIVE WINDOW: {obs.active_window}\n"
            f"SCREEN SUMMARY: {obs.vision_summary}\n"
            f"VISIBLE UI MARKS:\n{_format_marks(obs, 25)}\n"
            f"OCR EXCERPT: {obs.ocr_text[:400]}\n\n"
            f"AVAILABLE TOOLS:\n{tools_prompt}"
        )
        data = await self.llm.chat_json(
            [{"role": "user", "content": user_msg}],
            system_prompt=_PLAN_SYSTEM_PROMPT,
            image_bytes=image_bytes,
        )
        steps = [str(s) for s in data.get("steps", []) if str(s).strip()]
        return ExecutionPlan(
            goal=str(data.get("goal", goal)),
            reasoning=str(data.get("reasoning", "")),
            steps=steps or ["Inspect environment", "Execute goal", "Verify result"],
        )

    async def _next_action(
        self,
        goal: str,
        plan: ExecutionPlan,
        obs: ScreenObservation,
        history: list[dict[str, Any]],
        tools_prompt: str,
        *,
        image_bytes: bytes | None = None,
    ) -> ActionStep:
        user_msg = (
            f"GOAL: {goal}\n"
            f"PLAN: {json.dumps(plan.steps)}\n"
            f"ACTIVE WINDOW: {obs.active_window}\n"
            f"SCREEN SUMMARY: {obs.vision_summary}\n"
            f"SET-OF-MARKS UI ELEMENTS (use mark_id with click_mark / type_into_mark!):\n{_format_marks(obs, 35)}\n"
            f"RECENT HISTORY (last 5): {json.dumps(history[-5:])}\n\n"
            f"AVAILABLE TOOLS:\n{tools_prompt}"
        )
        data = await self.llm.chat_json(
            [{"role": "user", "content": user_msg}],
            system_prompt=_ACT_SYSTEM_PROMPT,
            image_bytes=image_bytes,
        )
        return ActionStep(
            thought=str(data.get("thought", "")),
            tool=str(data.get("tool", "finish")),
            args=data.get("args", {}) if isinstance(data.get("args"), dict) else {},
            expected_outcome=str(data.get("expected_outcome", "")),
        )

    async def _verify_step(
        self,
        goal: str,
        action: ActionStep,
        result: dict[str, Any],
        obs: ScreenObservation,
        screen_diff: float,
        *,
        image_bytes: bytes | None = None,
    ) -> VerificationResult:
        if not result.get("ok"):
            return VerificationResult(
                succeeded=False,
                confidence=0.95,
                explanation=f"Tool '{action.tool}' failed: {result.get('error', 'unknown error')}",
                should_replan=True,
                task_complete=False,
            )

        user_msg = (
            f"GOAL: {goal}\n"
            f"ACTION TAKEN: {action.model_dump_json()}\n"
            f"TOOL RESULT: {_preview_output(result.get('output'), 1200)}\n"
            f"SCREEN CHANGED RATIO: {screen_diff:.4f}\n"
            f"CURRENT WINDOW: {obs.active_window}\n"
            f"VISIBLE UI MARKS:\n{_format_marks(obs, 20)}"
        )
        try:
            data = await self.llm.chat_json(
                [{"role": "user", "content": user_msg}],
                system_prompt=_VERIFY_SYSTEM_PROMPT,
                image_bytes=image_bytes,
            )
            return VerificationResult(
                succeeded=bool(data.get("succeeded", True)),
                confidence=float(data.get("confidence", 0.7)),
                explanation=str(data.get("explanation", "Step executed.")),
                should_replan=bool(data.get("should_replan", False)),
                task_complete=bool(data.get("task_complete", False)),
                final_summary=str(data.get("final_summary", "")),
            )
        except Exception as exc:
            logger.debug("Verify LLM fallback: %s", exc)
            return VerificationResult(
                succeeded=True,
                confidence=0.5,
                explanation=f"Tool '{action.tool}' completed (screen diff={screen_diff:.3f}).",
                should_replan=False,
                task_complete=False,
            )

    async def _replan(
        self,
        goal: str,
        prev_plan: ExecutionPlan,
        obs: ScreenObservation,
        history: list[dict[str, Any]],
        tools_prompt: str,
    ) -> ExecutionPlan:
        user_msg = (
            f"GOAL: {goal}\n"
            f"PREVIOUS PLAN: {json.dumps(prev_plan.steps)}\n"
            f"EXECUTION HISTORY (last 5): {json.dumps(history[-5:])}\n"
            f"CURRENT WINDOW: {obs.active_window}\n"
            f"VISIBLE UI MARKS:\n{_format_marks(obs, 20)}\n"
            f"Adjust the remaining plan to recover from errors and complete the goal.\n\n"
            f"AVAILABLE TOOLS:\n{tools_prompt}"
        )
        data = await self.llm.chat_json(
            [{"role": "user", "content": user_msg}],
            system_prompt=_PLAN_SYSTEM_PROMPT,
        )
        steps = [str(s) for s in data.get("steps", []) if str(s).strip()]
        return ExecutionPlan(
            goal=str(data.get("goal", goal)),
            reasoning=str(data.get("reasoning", "Replanned after step feedback.")),
            steps=steps or prev_plan.steps,
        )


def _format_direct_tool_reply(tool_name: str, output: Any) -> str:
    if isinstance(output, dict):
        if tool_name == "get_system_info":
            batt = f" • Battery {output['battery_percent']:.0f}%" if output.get("battery_percent") is not None else ""
            return (
                f"🕒 {output.get('time')} ({output.get('date')})\n"
                f"CPU: {output.get('cpu_percent')}%  •  RAM: {output.get('memory_percent')}% "
                f"({output.get('memory_used_gb')}/{output.get('memory_total_gb')} GB)  •  "
                f"Disk: {output.get('disk_percent')}% ({output.get('disk_free_gb')} GB free)  •  "
                f"Up: {output.get('uptime')}{batt}"
            )
        if tool_name == "list_open_windows":
            pass
        if output.get("summary"):
            return str(output["summary"])
        if output.get("message"):
            return str(output["message"])
        if tool_name == "take_screenshot":
            return f"Screenshot captured ({output.get('width')}×{output.get('height')}). Active window: {output.get('active_window') or 'Desktop'}."
        if tool_name == "get_active_window":
            return f"Active window: {output.get('title') or 'Desktop'} ({output.get('process_name') or 'system'})."
    if isinstance(output, list) and tool_name == "list_open_windows":
        titles = [str(w.get("title", "")).strip() for w in output if isinstance(w, dict) and w.get("title")]
        if not titles:
            return "No visible open windows found."
        return "Open windows:\n" + "\n".join(f"• {t}" for t in titles[:12])
    return _preview_output(output, 600) or f"Completed {tool_name}."


def _preview_output(value: Any, limit: int = 500) -> str:
    if value is None:
        return ""
    try:
        text = json.dumps(value, ensure_ascii=False)
    except TypeError:
        text = str(value)
    return text if len(text) <= limit else text[:limit] + "…"
