"""Interruptible offline text-to-speech powered by pyttsx3 (Windows SAPI5)."""

from __future__ import annotations

import logging
import queue
import threading

logger = logging.getLogger("skypilot.voice.tts")


class TextToSpeech:
    """Thread-safe background TTS engine supporting immediate speech interruption."""

    def __init__(self, rate: int = 185, volume: float = 0.95) -> None:
        self.rate = rate
        self.volume = volume
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._stop_requested = threading.Event()
        self._speaking = threading.Event()
        self._engine = None
        self._thread = threading.Thread(target=self._worker, name="skypilot-tts", daemon=True)
        self._started = False

    @property
    def is_speaking(self) -> bool:
        return self._speaking.is_set()

    def _ensure_started(self) -> None:
        if not self._started:
            self._started = True
            self._thread.start()

    def speak(self, text: str, *, interrupt: bool = True) -> None:
        clean = text.strip()
        if not clean:
            return
        self._ensure_started()
        if interrupt:
            self.stop()
        self._stop_requested.clear()
        self._queue.put(clean)

    def stop(self) -> None:
        self._stop_requested.set()
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        if self._engine is not None:
            try:
                self._engine.stop()
            except Exception:
                pass
        self._speaking.clear()

    def _worker(self) -> None:
        try:
            import pyttsx3

            self._engine = pyttsx3.init()
            self._engine.setProperty("rate", self.rate)
            self._engine.setProperty("volume", self.volume)
        except Exception as exc:
            logger.warning("TTS initialization failed (pyttsx3): %s", exc)
            return

        while True:
            item = self._queue.get()
            if item is None:
                break
            if self._stop_requested.is_set():
                continue
            try:
                self._speaking.set()
                self._engine.say(item)
                self._engine.runAndWait()
            except Exception as exc:
                logger.warning("TTS playback error: %s", exc)
            finally:
                self._speaking.clear()
