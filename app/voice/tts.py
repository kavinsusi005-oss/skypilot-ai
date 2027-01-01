"""Multilingual Neural Text-to-Speech (edge-tts) with offline pyttsx3 (SAPI5) fallback.

Automatically detects English and regional Indian / global scripts (Tamil, Hindi,
Telugu, Malayalam, Kannada, Bengali, Gujarati, Punjabi, Urdu, Arabic, Chinese,
Japanese, Korean, Russian) and speaks replies using natural neural voices via
Windows built-in MCI playback (winmm.dll) — zero extra audio players needed.
"""

from __future__ import annotations

import asyncio
import ctypes
import logging
import os
import queue
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

logger = logging.getLogger("skypilot.voice.tts")

# Maps language code -> natural Microsoft Neural voice
NEURAL_VOICES: dict[str, str] = {
    "en-IN": "en-IN-NeerjaNeural",
    "en-US": "en-US-AriaNeural",
    "ta-IN": "ta-IN-PallaviNeural",
    "hi-IN": "hi-IN-SwaraNeural",
    "te-IN": "te-IN-ShrutiNeural",
    "ml-IN": "ml-IN-SobhanaNeural",
    "kn-IN": "kn-IN-SapnaNeural",
    "bn-IN": "bn-IN-TanishaaNeural",
    "mr-IN": "mr-IN-AarohiNeural",
    "gu-IN": "gu-IN-DhwaniNeural",
    "pa-IN": "pa-IN-OjasNeural",
    "ur-IN": "ur-IN-GulNeural",
    "ar-SA": "ar-SA-ZariyahNeural",
    "es-ES": "es-ES-ElviraNeural",
    "fr-FR": "fr-FR-DeniseNeural",
    "de-DE": "de-DE-KatjaNeural",
    "ja-JP": "ja-JP-NanamiNeural",
    "ko-KR": "ko-KR-SunHiNeural",
    "zh-CN": "zh-CN-XiaoxiaoNeural",
    "ru-RU": "ru-RU-SvetlanaNeural",
}

LANGUAGE_LABELS: list[tuple[str, str]] = [
    ("auto", "Auto"),
    ("en-IN", "English (IN)"),
    ("en-US", "English (US)"),
    ("ta-IN", "தமிழ் (Tamil)"),
    ("hi-IN", "हिन्दी (Hindi)"),
    ("te-IN", "తెలుగు (Telugu)"),
    ("ml-IN", "മലയാളം (Malayalam)"),
    ("kn-IN", "ಕನ್ನಡ (Kannada)"),
    ("bn-IN", "বাংলা (Bengali)"),
    ("mr-IN", "मराठी (Marathi)"),
    ("gu-IN", "ગુજરાતી (Gujarati)"),
    ("pa-IN", "ਪੰਜਾਬੀ (Punjabi)"),
    ("ur-IN", "اردو (Urdu)"),
]

_SCRIPT_RANGES: list[tuple[str, str]] = [
    ("ta-IN", r"[\u0B80-\u0BFF]"),  # Tamil
    ("te-IN", r"[\u0C00-\u0C7F]"),  # Telugu
    ("kn-IN", r"[\u0C80-\u0CFF]"),  # Kannada
    ("ml-IN", r"[\u0D00-\u0D7F]"),  # Malayalam
    ("bn-IN", r"[\u0980-\u09FF]"),  # Bengali
    ("gu-IN", r"[\u0A80-\u0AFF]"),  # Gujarati
    ("pa-IN", r"[\u0A00-\u0A7F]"),  # Gurmukhi / Punjabi
    ("hi-IN", r"[\u0900-\u097F]"),  # Devanagari (Hindi/Marathi)
    ("ur-IN", r"[\u0600-\u06FF]"),  # Arabic/Urdu script
    ("ja-JP", r"[\u3040-\u30FF]"),  # Japanese Hiragana/Katakana
    ("ko-KR", r"[\uAC00-\uD7AF]"),  # Korean Hangul
    ("zh-CN", r"[\u4E00-\u9FFF]"),  # Chinese Han
    ("ru-RU", r"[\u0400-\u04FF]"),  # Cyrillic
]


def detect_language_code(text: str, preferred: str = "auto") -> str:
    """Detect best TTS language code from text Unicode script, honoring explicit preference."""
    pref = (preferred or "auto").strip()
    if pref != "auto" and pref in NEURAL_VOICES:
        return pref
    best_lang = "en-IN"
    best_count = 0
    for lang, pattern in _SCRIPT_RANGES:
        count = len(re.findall(pattern, text))
        if count > best_count:
            best_count = count
            best_lang = lang
    return best_lang


def _clean_for_speech(text: str) -> str:
    """Strip emojis, markdown syntax, and noisy symbols so speech sounds natural."""
    s = re.sub(r"```[\s\S]*?```", " code block omitted. ", text)
    s = re.sub(r"https?://\S+", " link ", s)
    s = re.sub(r"[*_`#>•|]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:600]


def _mci_send(cmd: str) -> None:
    if sys.platform != "win32":
        return
    ctypes.windll.winmm.mciSendStringW(cmd, None, 0, 0)


def _play_mp3_windows(mp3_path: Path, stop_event: threading.Event) -> None:
    """Play an MP3 file via Windows MCI with instant stop/interrupt support."""
    alias = f"skypilot_tts_{threading.get_ident()}"
    _mci_send(f'close {alias}')
    _mci_send(f'open "{mp3_path}" type mpegvideo alias {alias}')
    try:
        _mci_send(f'play {alias}')
        buf = ctypes.create_unicode_buffer(64)
        # Wait up to 45s or until finished / interrupted
        deadline = time.monotonic() + 45.0
        while time.monotonic() < deadline:
            if stop_event.is_set():
                _mci_send(f'stop {alias}')
                break
            ctypes.windll.winmm.mciSendStringW(f'status {alias} mode', buf, 64, 0)
            if buf.value.strip().lower() not in ("playing", "seeking"):
                break
            time.sleep(0.1)
    finally:
        _mci_send(f'close {alias}')


class TextToSpeech:
    """Interruptible multilingual neural TTS with automatic script detection."""

    def __init__(self, rate: int = 185, volume: float = 0.95, language: str = "auto") -> None:
        self.rate = rate
        self.volume = volume
        self.language = language
        self.enabled = True
        self._queue: queue.Queue[tuple[str, str] | None] = queue.Queue()
        self._stop_requested = threading.Event()
        self._speaking = threading.Event()
        self._sapi_engine = None
        self._thread = threading.Thread(target=self._worker, name="skypilot-tts", daemon=True)
        self._started = False

    @property
    def is_speaking(self) -> bool:
        return self._speaking.is_set()

    def set_language(self, lang_code: str) -> None:
        self.language = lang_code.strip() or "auto"

    def _ensure_started(self) -> None:
        if not self._started:
            self._started = True
            self._thread.start()

    def speak(self, text: str, *, interrupt: bool = True, language: str | None = None) -> None:
        if not self.enabled:
            return
        clean = _clean_for_speech(text)
        if not clean:
            return
        self._ensure_started()
        if interrupt:
            self.stop()
        self._stop_requested.clear()
        self._queue.put((clean, language or self.language))

    def stop(self) -> None:
        self._stop_requested.set()
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        if self._sapi_engine is not None:
            try:
                self._sapi_engine.stop()
            except Exception:
                pass
        self._speaking.clear()

    def _synthesize_edge_tts(self, text: str, lang_code: str) -> Path | None:
        try:
            import edge_tts

            voice = NEURAL_VOICES.get(lang_code, NEURAL_VOICES["en-IN"])
            fd, tmp_name = tempfile.mkstemp(prefix="skypilot_tts_", suffix=".mp3")
            os.close(fd)
            tmp_path = Path(tmp_name)

            async def _run() -> None:
                comm = edge_tts.Communicate(text=text, voice=voice)
                await comm.save(str(tmp_path))

            asyncio.run(_run())
            if tmp_path.exists() and tmp_path.stat().st_size > 0:
                return tmp_path
            tmp_path.unlink(missing_ok=True)
            return None
        except Exception as exc:
            logger.debug("edge-tts failed (%s), falling back to SAPI5: %s", lang_code, exc)
            return None

    def _speak_sapi5(self, text: str) -> None:
        try:
            if self._sapi_engine is None:
                import pyttsx3

                self._sapi_engine = pyttsx3.init()
                self._sapi_engine.setProperty("rate", self.rate)
                self._sapi_engine.setProperty("volume", self.volume)
            self._sapi_engine.say(text)
            self._sapi_engine.runAndWait()
        except Exception as exc:
            logger.warning("Offline SAPI5 TTS unavailable: %s", exc)

    def _worker(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                break
            text, pref_lang = item
            if self._stop_requested.is_set():
                continue

            lang_code = detect_language_code(text, pref_lang)
            self._speaking.set()
            mp3_path: Path | None = None
            try:
                mp3_path = self._synthesize_edge_tts(text, lang_code)
                if mp3_path is not None and not self._stop_requested.is_set():
                    if sys.platform == "win32":
                        _play_mp3_windows(mp3_path, self._stop_requested)
                    else:
                        self._speak_sapi5(text)
                elif not self._stop_requested.is_set():
                    self._speak_sapi5(text)
            finally:
                if mp3_path is not None:
                    try:
                        mp3_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                self._speaking.clear()
