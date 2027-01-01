"""Push-to-talk speech-to-text using sounddevice + Whisper API or SpeechRecognition."""

from __future__ import annotations

import io
import logging
import threading
import wave
from pathlib import Path

import httpx

logger = logging.getLogger("skypilot.voice.stt")


class STTError(RuntimeError):
    """Raised when microphone recording or transcription fails."""


class SpeechToText:
    """Explicit push-to-talk recorder & multi-backend speech transcriber.

    Never records continuously unless the user explicitly invokes start_recording().
    """

    def __init__(self, sample_rate: int = 16000) -> None:
        self.sample_rate = sample_rate
        self._recording = threading.Event()
        self._frames: list[bytes] = []
        self._stream = None
        self._lock = threading.Lock()

    @property
    def is_recording(self) -> bool:
        return self._recording.is_set()

    def is_microphone_available(self) -> tuple[bool, str]:
        try:
            import sounddevice as sd

            devices = sd.query_devices()
            inputs = [d for d in devices if d.get("max_input_channels", 0) > 0]
            if not inputs:
                return False, "No microphone input device detected."
            return True, f"{len(inputs)} microphone device(s) available."
        except Exception as exc:
            return False, f"Microphone library unavailable: {exc}"

    def start_recording(self) -> None:
        if self._recording.is_set():
            return
        try:
            import numpy as np
            import sounddevice as sd
        except ImportError as exc:
            raise STTError("sounddevice/numpy required for recording. Install requirements.txt.") from exc

        with self._lock:
            self._frames = []

        def _callback(indata: np.ndarray, frames: int, time_info, status) -> None:  # type: ignore[no-untyped-def]
            if status:
                logger.debug("Audio input status: %s", status)
            if self._recording.is_set():
                pcm = (indata[:, 0] * 32767.0).clip(-32768, 32767).astype(np.int16)
                with self._lock:
                    self._frames.append(pcm.tobytes())

        try:
            self._recording.set()
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="float32",
                callback=_callback,
            )
            self._stream.start()
        except Exception as exc:
            self._recording.clear()
            raise STTError(f"Failed to start microphone capture: {exc}") from exc

    def stop_recording(self) -> bytes:
        self._recording.clear()
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

        with self._lock:
            pcm_bytes = b"".join(self._frames)
            self._frames = []

        if not pcm_bytes:
            raise STTError("No audio captured. Check your microphone and try speaking again.")

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm_bytes)
        return buf.getvalue()

    def transcribe_wav_bytes(self, wav_bytes: bytes, *, whisper_api_key: str = "", language: str = "auto") -> str:
        """Transcribe WAV bytes via OpenAI Whisper API (if key set) or SpeechRecognition fallback."""
        lang_tag = None if not language or language == "auto" else language
        if whisper_api_key:
            try:
                data = {"model": "whisper-1"}
                if lang_tag:
                    data["language"] = lang_tag.split("-")[0]
                resp = httpx.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {whisper_api_key}"},
                    files={"file": ("audio.wav", wav_bytes, "audio/wav")},
                    data=data,
                    timeout=30.0,
                )
                if resp.status_code < 400:
                    text = str(resp.json().get("text", "")).strip()
                    if text:
                        return text
                else:
                    logger.warning("Whisper API error %s: %s", resp.status_code, resp.text[:200])
            except Exception as exc:
                logger.warning("Whisper API call failed: %s", exc)

        # Fallback: SpeechRecognition Google Web Speech API (supports ta-IN, hi-IN, te-IN, ml-IN, kn-IN, en-IN, etc.)
        try:
            import speech_recognition as sr

            recognizer = sr.Recognizer()
            with sr.AudioFile(io.BytesIO(wav_bytes)) as source:
                audio = recognizer.record(source)
            kwargs = {"language": lang_tag} if lang_tag else {}
            return str(recognizer.recognize_google(audio, **kwargs)).strip()
        except ImportError as exc:
            raise STTError(
                "No transcription backend available. Set OPENAI_API_KEY/WHISPER_API_KEY or install SpeechRecognition."
            ) from exc
        except Exception as exc:
            raise STTError(f"Speech recognition failed: {exc}") from exc

    def transcribe_file(self, path: str | Path, *, whisper_api_key: str = "") -> str:
        return self.transcribe_wav_bytes(Path(path).read_bytes(), whisper_api_key=whisper_api_key)
