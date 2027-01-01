"""Background Qt worker threads keeping the desktop GUI responsive."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QThread, Signal

from app.planner.task_manager import AgentRuntime
from app.utils.async_runner import run_coroutine_sync


class TaskWorker(QThread):
    """Runs an autonomous planner task in a background thread."""

    event_emitted = Signal(dict)
    finished_result = Signal(dict)
    failed = Signal(str)

    def __init__(
        self,
        runtime: AgentRuntime,
        goal: str,
        agent_mode: str,
        conversation_id: str | None,
        *,
        attached_file_context: str = "",
        preferred_language: str = "auto",
    ) -> None:
        super().__init__()
        self.runtime = runtime
        self.goal = goal
        self.agent_mode = agent_mode
        self.conversation_id = conversation_id
        self.attached_file_context = attached_file_context
        self.preferred_language = preferred_language

    def run(self) -> None:
        try:
            result = run_coroutine_sync(
                self.runtime.planner.handle_message(
                    self.goal,
                    agent_mode=self.agent_mode,
                    conversation_id=self.conversation_id,
                    attached_file_context=self.attached_file_context,
                    preferred_language=self.preferred_language,
                    on_event=lambda evt: self.event_emitted.emit(evt),
                )
            )
            self.finished_result.emit(result)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class ObserveWorker(QThread):
    """Captures and analyzes a screenshot without freezing the GUI."""

    observed = Signal(dict)
    failed = Signal(str)

    def __init__(self, runtime: AgentRuntime, *, use_vision_llm: bool = False) -> None:
        super().__init__()
        self.runtime = runtime
        self.use_vision_llm = use_vision_llm

    def run(self) -> None:
        try:
            obs = run_coroutine_sync(
                self.runtime.observer.observe(use_vision_llm=self.use_vision_llm, save=True)
            )
            self.observed.emit(obs.model_dump())
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class VoiceTranscribeWorker(QThread):
    """Stops active push-to-talk recording and transcribes audio off the UI thread."""

    transcribed = Signal(str)
    failed = Signal(str)

    def __init__(self, runtime: AgentRuntime) -> None:
        super().__init__()
        self.runtime = runtime

    def run(self) -> None:
        try:
            text = self.runtime.voice.finish_listening_and_transcribe()
            self.transcribed.emit(text)
        except Exception as exc:
            self.failed.emit(str(exc))


class ConnectionTestWorker(QThread):
    """Tests active LLM provider connectivity asynchronously."""

    completed = Signal(bool, str)

    def __init__(self, runtime: AgentRuntime) -> None:
        super().__init__()
        self.runtime = runtime

    def run(self) -> None:
        ok, msg = run_coroutine_sync(self.runtime.llm.test_connection())
        self.completed.emit(ok, msg)


class GenericWorker(QThread):
    """Runs an arbitrary quick tool callable off the main thread."""

    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self.fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self.fn())
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")
