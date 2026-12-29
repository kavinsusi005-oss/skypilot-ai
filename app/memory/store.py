"""High-level memory manager backed by SQLite plus in-memory observation cache."""

from __future__ import annotations

import hashlib
import time
from typing import Any

from app.database.db import Database


class MemoryStore:
    """Persists conversation history and caches recent observations to minimize API calls."""

    def __init__(self, db: Database, cache_ttl_sec: float = 10.0) -> None:
        self.db = db
        self.cache_ttl_sec = cache_ttl_sec
        self._observation_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def ensure_conversation(self, conversation_id: str | None, title: str, agent_mode: str = "computer") -> str:
        if conversation_id:
            return conversation_id
        return self.db.create_conversation(title=title, agent_mode=agent_mode)

    def record_message(
        self, conversation_id: str, role: str, content: str, metadata: dict[str, Any] | None = None
    ) -> str:
        return self.db.add_message(conversation_id, role, content, metadata)

    def get_history_for_llm(self, conversation_id: str, max_messages: int = 20) -> list[dict[str, str]]:
        messages = self.db.get_messages(conversation_id)[-max_messages:]
        return [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] in ("user", "assistant")]

    @staticmethod
    def fingerprint_bytes(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()[:16]

    def get_cached_observation(self, image_bytes: bytes) -> dict[str, Any] | None:
        key = self.fingerprint_bytes(image_bytes)
        entry = self._observation_cache.get(key)
        if not entry:
            return None
        ts, payload = entry
        if time.monotonic() - ts > self.cache_ttl_sec:
            self._observation_cache.pop(key, None)
            return None
        return payload

    def cache_observation(self, image_bytes: bytes, observation: dict[str, Any]) -> None:
        key = self.fingerprint_bytes(image_bytes)
        self._observation_cache[key] = (time.monotonic(), observation)
        if len(self._observation_cache) > 32:
            oldest_key = min(self._observation_cache, key=lambda k: self._observation_cache[k][0])
            self._observation_cache.pop(oldest_key, None)

    def clear_cache(self) -> None:
        self._observation_cache.clear()
