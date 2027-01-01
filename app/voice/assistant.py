"""Voice assistant coordinator supporting push-to-talk, opt-in wake word, and interruption."""

from __future__ import annotations

import logging

from app.config.settings import AppSettings
from app.security.vault import CredentialVault
from app.voice.stt import SpeechToText
from app.voice.tts import TextToSpeech

logger = logging.getLogger("skypilot.voice.assistant")


class VoiceAssistant:
    """Coordinates push-to-talk recording, wake-word filtering, transcription, and TTS replies."""

    def __init__(self, settings: AppSettings, vault: CredentialVault) -> None:
        self.settings = settings
        self.vault = vault
        self.stt = SpeechToText()
        self.tts = TextToSpeech()
        self.language = "auto"
        self.wake_word_enabled = settings.wake_word_enabled
        self.wake_word = settings.wake_word.strip().lower()

    def set_language(self, lang_code: str) -> None:
        self.language = (lang_code or "auto").strip()
        self.tts.set_language(self.language)

    def _whisper_key(self) -> str:
        return self.vault.get_secret("WHISPER_API_KEY", env_fallback="WHISPER_API_KEY") or self.vault.get_secret(
            "OPENAI_API_KEY", env_fallback="OPENAI_API_KEY"
        )

    def begin_listening(self) -> None:
        # Interrupt active speech when user presses push-to-talk
        self.tts.stop()
        self.stt.start_recording()

    def finish_listening_and_transcribe(self) -> str:
        wav_bytes = self.stt.stop_recording()
        transcript = self.stt.transcribe_wav_bytes(
            wav_bytes,
            whisper_api_key=self._whisper_key(),
            language=self.language,
        )
        return self.strip_wake_word_if_needed(transcript)

    def strip_wake_word_if_needed(self, transcript: str) -> str:
        if not self.wake_word_enabled or not self.wake_word:
            return transcript.strip()
        low = transcript.strip().lower()
        if low.startswith(self.wake_word):
            return transcript.strip()[len(self.wake_word) :].lstrip(" ,.:;-").strip()
        return transcript.strip()

    def speak(self, text: str) -> None:
        self.tts.speak(text, interrupt=True)

    def interrupt(self) -> None:
        self.tts.stop()
        if self.stt.is_recording:
            try:
                self.stt.stop_recording()
            except Exception:
                pass
