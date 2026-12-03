"""Ollama requirement parser (local LLM, structured JSON output) — the backup provider.

Prompt, schema and guards are shared with the OpenAI parser (see extraction.py).
"""
from __future__ import annotations

import httpx

from app.ai.base import ParseResult
from app.ai.extraction import (  # noqa: F401  (re-exported for existing imports)
    PROMPT_VERSION,
    SCHEMA,
    SYSTEM_PROMPT,
    decode_model_json,
    extracted_fields,
    guard_numbers,
)
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode

_fields = extracted_fields  # backwards-compatible alias


class OllamaRequirementParser:
    name = "ollama"

    def __init__(self, settings: Settings) -> None:
        self.s = settings

    async def available(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(1.0, connect=0.6)) as client:
                r = await client.get(f"{self.s.ollama_base_url}/api/tags")
                return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def parse_requirements(self, prompt: str, context: dict) -> ParseResult:
        body = {
            "model": self.s.ollama_model,
            "stream": False,
            "format": SCHEMA,
            "options": {"temperature": 0, "num_predict": 800},
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
        }
        last_err: Exception | None = None
        for _attempt in range(2):  # bounded retry for transient failures
            try:
                async with httpx.AsyncClient(timeout=self.s.ollama_timeout_seconds) as client:
                    r = await client.post(f"{self.s.ollama_base_url}/api/chat", json=body)
                if r.status_code != 200:
                    raise AppError(ErrorCode.LLM_UNAVAILABLE, f"Ollama returned HTTP {r.status_code}", 503)
                try:
                    content = r.json().get("message", {}).get("content", "")
                except (ValueError, AttributeError):
                    raise AppError(ErrorCode.LLM_OUTPUT_INVALID, "Local model returned a malformed response", 502)
                data = decode_model_json(content if isinstance(content, str) else "")
                notes: list[str] = []
                data = guard_numbers(data, prompt, notes)
                return ParseResult(data=data, fields=extracted_fields(data), notes=notes, provider="ollama",
                                   model=self.s.ollama_model, prompt_version=PROMPT_VERSION)
            except httpx.TimeoutException:
                # a slow local model will be slow again: fall through to the next parser instead of doubling the wait
                raise AppError(ErrorCode.LLM_UNAVAILABLE,
                               f"Local model timed out after {self.s.ollama_timeout_seconds:g} s", 503)
            except httpx.HTTPError as e:
                last_err = e
        raise AppError(ErrorCode.LLM_UNAVAILABLE, f"Local model unavailable ({type(last_err).__name__})", 503)
