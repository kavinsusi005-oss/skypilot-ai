"""Unified multi-provider LLM API abstraction supporting text, JSON, and vision.

Supported providers:
- OpenAI (gpt-4o, gpt-4o-mini, gpt-4.1, etc.)
- Google Gemini (gemini-2.5-flash, gemini-2.5-pro, etc.)
- Anthropic Claude (claude-sonnet-4-20250514, etc.)
- Ollama local server (llama3.2-vision, qwen2.5-vl, llava, etc.)
- Custom OpenAI-compatible endpoints (Groq, OpenRouter, DeepSeek, LM Studio, vLLM)
"""

from __future__ import annotations

import base64
import json
import logging
import re
from typing import Any

import httpx

from app.config.settings import AppSettings, ProviderName
from app.security.vault import CredentialVault
from app.utils.retry import async_retry

logger = logging.getLogger("skypilot.llm")


class LLMError(RuntimeError):
    """Raised when an LLM API call fails or is misconfigured."""


class LLMClient:
    """Async/configurable LLM client with vision support and JSON extraction."""

    def __init__(
        self,
        settings: AppSettings,
        vault: CredentialVault,
        *,
        timeout_sec: float = 60.0,
    ) -> None:
        self.settings = settings
        self.vault = vault
        self.timeout_sec = timeout_sec

    def active_provider(self) -> ProviderName:
        return self.settings.provider

    def active_model(self) -> str:
        return self.settings.model

    def supports_vision(self, provider: ProviderName | None = None, model: str | None = None) -> bool:
        """Heuristic check whether the active model accepts image inputs."""
        p = (provider or self.settings.provider).lower()
        m = (model or self.settings.model).lower()
        if p == "gemini":
            return True
        if p == "anthropic":
            return "claude" in m
        if p == "openrouter":
            return any(tok in m for tok in ("vl", "vision", "gemma-3", "gemma-4", "gpt-4o", "claude", "gemini"))
        vision_tokens = ("vision", "-vl", "llava", "gpt-4o", "gpt-4.1", "gpt-4-turbo", "pixtral", "gemma3", "moondream", "minicpm-v")
        return any(tok in m for tok in vision_tokens)

    def list_ollama_models(self) -> list[str]:
        """Discover locally installed Ollama models synchronously."""
        base = self.settings.ollama_base_url.rstrip("/")
        try:
            resp = httpx.get(f"{base}/api/tags", timeout=3.0)
            if resp.status_code < 400:
                return [str(m["name"]) for m in resp.json().get("models", []) if "name" in m]
        except Exception:
            pass
        return []

    def get_api_key(self, provider: ProviderName | None = None) -> str:
        p = provider or self.settings.provider
        if p == "openai":
            return self.vault.get_secret("OPENAI_API_KEY", env_fallback="OPENAI_API_KEY")
        if p == "gemini":
            return self.vault.get_secret("GEMINI_API_KEY", env_fallback="GEMINI_API_KEY")
        if p == "anthropic":
            return self.vault.get_secret("ANTHROPIC_API_KEY", env_fallback="ANTHROPIC_API_KEY")
        if p == "openrouter":
            return self.vault.get_secret("OPENROUTER_API_KEY", env_fallback="OPENROUTER_API_KEY")
        if p == "custom":
            return self.vault.get_secret("CUSTOM_API_KEY", env_fallback="CUSTOM_API_KEY")
        return ""

    def is_configured(self, provider: ProviderName | None = None) -> bool:
        p = provider or self.settings.provider
        if p == "ollama":
            return bool(self.settings.ollama_base_url.strip())
        if p == "custom":
            return bool(self.settings.custom_api_base_url.strip())
        return bool(self.get_api_key(p))

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        system_prompt: str = "",
        image_bytes: bytes | None = None,
        image_mime: str = "image/png",
        temperature: float = 0.2,
        json_mode: bool = False,
        max_tokens: int = 2048,
    ) -> str:
        provider = self.settings.provider
        model = self.settings.model

        async def _call() -> str:
            if provider == "openai":
                key = self.get_api_key("openai")
                if not key:
                    raise LLMError(
                        "OpenAI API key is not configured. Add OPENAI_API_KEY in Settings → API Configuration or .env."
                    )
                return await self._call_openai_compat(
                    base_url="https://api.openai.com/v1",
                    api_key=key,
                    model=model,
                    messages=messages,
                    system_prompt=system_prompt,
                    image_bytes=image_bytes,
                    image_mime=image_mime,
                    temperature=temperature,
                    json_mode=json_mode,
                    max_tokens=max_tokens,
                )
            if provider == "custom":
                base = self.settings.custom_api_base_url.rstrip("/")
                if not base:
                    raise LLMError(
                        "Custom API Base URL is not configured. Set CUSTOM_API_BASE_URL in Settings or .env."
                    )
                return await self._call_openai_compat(
                    base_url=base,
                    api_key=self.get_api_key("custom"),
                    model=model,
                    messages=messages,
                    system_prompt=system_prompt,
                    image_bytes=image_bytes,
                    image_mime=image_mime,
                    temperature=temperature,
                    json_mode=json_mode,
                    max_tokens=max_tokens,
                )
            if provider == "gemini":
                key = self.get_api_key("gemini")
                if not key:
                    raise LLMError(
                        "Gemini API key is not configured. Add GEMINI_API_KEY in Settings → API Configuration or .env."
                    )
                return await self._call_gemini(
                    api_key=key,
                    model=model,
                    messages=messages,
                    system_prompt=system_prompt,
                    image_bytes=image_bytes,
                    image_mime=image_mime,
                    temperature=temperature,
                    json_mode=json_mode,
                    max_tokens=max_tokens,
                )
            if provider == "anthropic":
                key = self.get_api_key("anthropic")
                if not key:
                    raise LLMError(
                        "Anthropic API key is not configured. Add ANTHROPIC_API_KEY in Settings → API Configuration or .env."
                    )
                return await self._call_anthropic(
                    api_key=key,
                    model=model,
                    messages=messages,
                    system_prompt=system_prompt,
                    image_bytes=image_bytes,
                    image_mime=image_mime,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
            if provider == "openrouter":
                key = self.get_api_key("openrouter")
                if not key:
                    raise LLMError(
                        "OpenRouter API key is not configured. Add OPENROUTER_API_KEY in Settings → API Configuration or .env."
                    )
                return await self._call_openrouter_pool(
                    api_key=key,
                    primary_model=model,
                    messages=messages,
                    system_prompt=system_prompt,
                    image_bytes=image_bytes,
                    image_mime=image_mime,
                    temperature=temperature,
                    json_mode=json_mode,
                    max_tokens=max_tokens,
                )
            if provider == "ollama":
                return await self._call_ollama(
                    base_url=self.settings.ollama_base_url.rstrip("/"),
                    model=model,
                    messages=messages,
                    system_prompt=system_prompt,
                    image_bytes=image_bytes,
                    temperature=temperature,
                    json_mode=json_mode,
                )
            raise LLMError(f"Unsupported provider: {provider}")

        return await async_retry(
            _call,
            retries=2,
            base_delay=0.8,
            exceptions=(httpx.TimeoutException, httpx.NetworkError),
            label=f"LLM[{provider}:{model}]",
        )

    async def chat_json(
        self,
        messages: list[dict[str, str]],
        *,
        system_prompt: str = "",
        image_bytes: bytes | None = None,
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        raw = await self.chat(
            messages,
            system_prompt=system_prompt,
            image_bytes=image_bytes,
            temperature=temperature,
            json_mode=True,
        )
        return extract_json_object(raw)

    async def test_connection(self) -> tuple[bool, str]:
        try:
            reply = await self.chat(
                [{"role": "user", "content": "Reply with exactly: OK"}],
                temperature=0.0,
                max_tokens=16,
            )
            return True, f"Connected to {self.settings.provider} ({self.settings.model}): {reply.strip()[:80]}"
        except Exception as exc:
            return False, str(exc)

    async def _call_openai_compat(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        messages: list[dict[str, str]],
        system_prompt: str,
        image_bytes: bytes | None,
        image_mime: str,
        temperature: float,
        json_mode: bool,
        max_tokens: int,
    ) -> str:
        payload_msgs: list[dict[str, Any]] = []
        if system_prompt:
            payload_msgs.append({"role": "system", "content": system_prompt})
        for i, msg in enumerate(messages):
            is_last_user = image_bytes is not None and i == len(messages) - 1 and msg["role"] == "user"
            if is_last_user:
                b64 = base64.b64encode(image_bytes).decode("ascii")
                payload_msgs.append(
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": msg["content"]},
                            {"type": "image_url", "image_url": {"url": f"data:{image_mime};base64,{b64}"}},
                        ],
                    }
                )
            else:
                payload_msgs.append({"role": msg["role"], "content": msg["content"]})

        body: dict[str, Any] = {
            "model": model,
            "messages": payload_msgs,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        endpoint = f"{base_url}/chat/completions"
        async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
            resp = await client.post(endpoint, headers=headers, json=body)
        if resp.status_code >= 400:
            raise LLMError(f"API error {resp.status_code} from {endpoint}: {resp.text[:400]}")
        data = resp.json()
        try:
            content = data["choices"][0]["message"].get("content")
            if content is None or not str(content).strip():
                raise LLMError(f"Empty content returned from {endpoint}")
            return str(content)
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected OpenAI-compatible response shape: {data}") from exc

    async def _call_gemini(
        self,
        *,
        api_key: str,
        model: str,
        messages: list[dict[str, str]],
        system_prompt: str,
        image_bytes: bytes | None,
        image_mime: str,
        temperature: float,
        json_mode: bool,
        max_tokens: int,
    ) -> str:
        contents: list[dict[str, Any]] = []
        for i, msg in enumerate(messages):
            role = "model" if msg["role"] == "assistant" else "user"
            parts: list[dict[str, Any]] = [{"text": msg["content"]}]
            if image_bytes is not None and i == len(messages) - 1 and role == "user":
                parts.append(
                    {
                        "inlineData": {
                            "mimeType": image_mime,
                            "data": base64.b64encode(image_bytes).decode("ascii"),
                        }
                    }
                )
            contents.append({"role": role, "parts": parts})

        gen_config: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        }
        if json_mode:
            gen_config["responseMimeType"] = "application/json"

        body: dict[str, Any] = {"contents": contents, "generationConfig": gen_config}
        if system_prompt:
            body["systemInstruction"] = {"parts": [{"text": system_prompt}]}

        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
            resp = await client.post(endpoint, params={"key": api_key}, json=body)
        if resp.status_code >= 400:
            raise LLMError(f"Gemini API error {resp.status_code}: {resp.text[:400]}")
        data = resp.json()
        try:
            parts = data["candidates"][0]["content"]["parts"]
            return "".join(str(p.get("text", "")) for p in parts)
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected Gemini response shape: {data}") from exc

    async def _call_anthropic(
        self,
        *,
        api_key: str,
        model: str,
        messages: list[dict[str, str]],
        system_prompt: str,
        image_bytes: bytes | None,
        image_mime: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        payload_msgs: list[dict[str, Any]] = []
        for i, msg in enumerate(messages):
            role = "assistant" if msg["role"] == "assistant" else "user"
            if image_bytes is not None and i == len(messages) - 1 and role == "user":
                content: Any = [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": image_mime,
                            "data": base64.b64encode(image_bytes).decode("ascii"),
                        },
                    },
                    {"type": "text", "text": msg["content"]},
                ]
            else:
                content = msg["content"]
            payload_msgs.append({"role": role, "content": content})

        body: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": payload_msgs,
        }
        if system_prompt:
            body["system"] = system_prompt

        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
            resp = await client.post("https://api.anthropic.com/v1/messages", headers=headers, json=body)
        if resp.status_code >= 400:
            raise LLMError(f"Anthropic API error {resp.status_code}: {resp.text[:400]}")
        data = resp.json()
        try:
            return "".join(str(b.get("text", "")) for b in data["content"] if b.get("type") == "text")
        except (KeyError, TypeError) as exc:
            raise LLMError(f"Unexpected Anthropic response shape: {data}") from exc

    async def _call_ollama(
        self,
        *,
        base_url: str,
        model: str,
        messages: list[dict[str, str]],
        system_prompt: str,
        image_bytes: bytes | None,
        temperature: float,
        json_mode: bool,
    ) -> str:
        payload_msgs: list[dict[str, Any]] = []
        if system_prompt:
            payload_msgs.append({"role": "system", "content": system_prompt})
        for i, msg in enumerate(messages):
            entry: dict[str, Any] = {"role": msg["role"], "content": msg["content"]}
            if image_bytes is not None and i == len(messages) - 1 and msg["role"] == "user":
                entry["images"] = [base64.b64encode(image_bytes).decode("ascii")]
            payload_msgs.append(entry)

        body: dict[str, Any] = {
            "model": model,
            "messages": payload_msgs,
            "stream": False,
            "options": {"temperature": temperature, "num_ctx": 8192},
        }
        if json_mode:
            body["format"] = "json"

        endpoint = f"{base_url}/api/chat"
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.post(endpoint, json=body)
        except httpx.ConnectError as exc:
            raise LLMError(
                f"Cannot reach Ollama server at {base_url}. Ensure Ollama is running (`ollama serve`)."
            ) from exc
        if resp.status_code >= 400:
            raise LLMError(f"Ollama error {resp.status_code}: {resp.text[:400]}")
        data = resp.json()
        return str(data.get("message", {}).get("content", ""))

    async def _call_openrouter_pool(
        self,
        *,
        api_key: str,
        primary_model: str,
        messages: list[dict[str, str]],
        system_prompt: str,
        image_bytes: bytes | None,
        image_mime: str,
        temperature: float,
        json_mode: bool,
        max_tokens: int,
    ) -> str:
        """OpenRouter client with automatic free-tier fallback pool (inspired by Mark-XXXIX-OR)."""
        from app.config.settings import DEFAULT_MODELS

        candidates: list[str] = []
        if primary_model:
            candidates.append(primary_model)
        for fallback in DEFAULT_MODELS.get("openrouter", []):
            if fallback not in candidates:
                candidates.append(fallback)
        if image_bytes is not None:
            candidates = [m for m in candidates if self.supports_vision("openrouter", m)] or candidates[:2]

        last_err = ""
        for candidate in candidates:
            try:
                return await self._call_openai_compat(
                    base_url="https://openrouter.ai/api/v1",
                    api_key=api_key,
                    model=candidate,
                    messages=messages,
                    system_prompt=system_prompt,
                    image_bytes=image_bytes,
                    image_mime=image_mime,
                    temperature=temperature,
                    json_mode=False if ":free" in candidate else json_mode,
                    max_tokens=max_tokens,
                )
            except Exception as exc:
                last_err = str(exc)
                logger.warning("OpenRouter model %s failed (%s), trying next fallback…", candidate, last_err[:120])
                continue
        raise LLMError(f"All OpenRouter fallback models failed. Last error: {last_err}")


def extract_json_object(raw: str) -> dict[str, Any]:
    """Robustly parse a JSON object from an LLM response (handles markdown code fences)."""
    text = raw.strip()
    if not text:
        raise ValueError("Empty LLM response; expected JSON object.")
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence_match:
        parsed = json.loads(fence_match.group(1))
        if isinstance(parsed, dict):
            return parsed

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        parsed = json.loads(text[start : end + 1])
        if isinstance(parsed, dict):
            return parsed

    raise ValueError(f"Could not extract valid JSON object from LLM output: {text[:300]}")
