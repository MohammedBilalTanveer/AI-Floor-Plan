"""OpenAI requirement parser (hosted LLM) — the primary provider when an API key is set.

Uses the Chat Completions API with a JSON-schema response format, temperature 0,
the shared versioned prompt and the same anti-hallucination guard as Ollama.
The API key stays server-side and never appears in logs, errors or responses.
"""
from __future__ import annotations

import asyncio

import httpx

from app.ai.base import ParseResult
from app.ai.extraction import (
    PROMPT_VERSION,
    SCHEMA,
    SYSTEM_PROMPT,
    decode_model_json,
    extracted_fields,
    guard_numbers,
)
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode


class OpenAIRequirementParser:
    name = "openai"

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.s = settings
        self.transport = transport  # injectable for tests

    def configured(self) -> bool:
        key = self.s.openai_api_key
        return key is not None and bool(key.get_secret_value().strip())

    async def parse_requirements(self, prompt: str, context: dict) -> ParseResult:
        if not self.configured():
            raise AppError(ErrorCode.LLM_UNAVAILABLE, "OpenAI API key is not configured", 503)
        body = {
            "model": self.s.openai_model,
            "temperature": 0,
            "max_completion_tokens": 1200,
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "floor_plan_requirements", "schema": SCHEMA, "strict": False}},
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
        }
        headers = {"Authorization": f"Bearer {self.s.openai_api_key.get_secret_value().strip()}"}  # type: ignore[union-attr]
        url = f"{self.s.openai_base_url.rstrip('/')}/chat/completions"
        last = "network error"
        async with httpx.AsyncClient(timeout=self.s.openai_timeout_seconds, transport=self.transport) as client:
            for attempt in range(2):  # bounded retry for rate limits / transient server errors only
                try:
                    r = await client.post(url, json=body, headers=headers)
                except httpx.TimeoutException:
                    raise AppError(ErrorCode.LLM_UNAVAILABLE,
                                   f"OpenAI timed out after {self.s.openai_timeout_seconds:g} s", 503)
                except httpx.HTTPError as e:
                    last = type(e).__name__
                    continue
                if r.status_code in (401, 403):
                    raise AppError(ErrorCode.LLM_UNAVAILABLE, "OpenAI rejected the API key", 503)
                if r.status_code == 429 or r.status_code >= 500:
                    last = f"HTTP {r.status_code}"
                    if attempt == 0:
                        await asyncio.sleep(0.6)
                    continue
                if r.status_code != 200:
                    raise AppError(ErrorCode.LLM_UNAVAILABLE, f"OpenAI returned HTTP {r.status_code}", 503)
                try:
                    message = r.json()["choices"][0]["message"]
                except (ValueError, KeyError, IndexError, TypeError):
                    raise AppError(ErrorCode.LLM_OUTPUT_INVALID, "Unexpected OpenAI response shape", 502)
                if message.get("refusal"):
                    raise AppError(ErrorCode.LLM_OUTPUT_INVALID, "OpenAI declined to extract requirements", 502)
                data = decode_model_json(message.get("content") or "")
                notes: list[str] = []
                data = guard_numbers(data, prompt, notes)
                return ParseResult(data=data, fields=extracted_fields(data), notes=notes, provider="openai",
                                   model=self.s.openai_model, prompt_version=PROMPT_VERSION)
        raise AppError(ErrorCode.LLM_UNAVAILABLE, f"OpenAI unavailable ({last})", 503)
