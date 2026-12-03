"""Providers of an AI-guided Vastu strategy (schemas/layout_strategy.py): OpenAI, a local Ollama model, and the
deterministic rules provider that always works (no key, no network).

A provider only *recommends*: zones, areas, adjacencies, conflicts. It never draws. Its answer is untrusted until
services/vastu_recommendations.py has validated it against the schema and the brief. API keys stay on the server and
never appear in a prompt, a log line, an error or a response; the prompt carries no project name or account detail.
"""
from __future__ import annotations

import asyncio
import json

import httpx

from app.ai.extraction import decode_model_json
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.schemas.layout_strategy import strategy_json_schema

STRATEGY_PROMPT_VERSION = "vastu-strategy-1.0"
MAX_TOKENS = 1500

SYSTEM_PROMPT = """You are a Vastu Shastra planning adviser for a residential floor-plan engine.
You recommend a placement STRATEGY only: which of the nine Vastu zones (NW N NE / W C E / SW S SE, on the house
footprint, north up) each room should lie in, target room areas in square metres, which rooms should be adjacent,
near or apart, the conflicts you see and alternatives.
Rules you must follow:
- Never output coordinates, dimensions of walls, polygons, drawings, SVG, DXF or code. Zones and areas only.
- Use only the rooms listed in the brief; do not invent rooms.
- The three critical anchors are fixed by the active profile: main entrance, kitchen, master bedroom. Recommend them in
  their target zones. If the brief makes a target impossible (for example the road does not reach the north-east),
  say so in "conflicts" instead of pretending.
- The main entrance can only be on a side the road reaches (listed in the brief).
- Answer with one JSON object that matches the given schema exactly, no other text."""


def brief_for_prompt(brief: dict) -> str:
    """The brief as the model sees it: rooms, plot, facing, road sides, anchors. No names, ids or account data."""
    return json.dumps(brief, sort_keys=True, ensure_ascii=True)


class OpenAIStrategyProvider:
    name = "openai"

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.s = settings
        self.transport = transport  # injectable for tests
        self.model = settings.openai_model

    def configured(self) -> bool:
        key = self.s.openai_api_key
        return key is not None and bool(key.get_secret_value().strip())

    async def recommend(self, brief: dict) -> dict:
        if not self.configured():
            raise AppError(ErrorCode.LLM_UNAVAILABLE, "OpenAI API key is not configured", 503)
        body = {
            "model": self.s.openai_model,
            "temperature": 0,
            "max_completion_tokens": MAX_TOKENS,
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "vastu_layout_strategy", "schema": strategy_json_schema(),
                                                "strict": False}},
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": brief_for_prompt(brief)}],
        }
        headers = {"Authorization": f"Bearer {self.s.openai_api_key.get_secret_value().strip()}"}  # type: ignore[union-attr]
        url = f"{self.s.openai_base_url.rstrip('/')}/chat/completions"
        last = "network error"
        async with httpx.AsyncClient(timeout=self.s.openai_timeout_seconds, transport=self.transport) as client:
            for attempt in range(2):  # one retry, for rate limits and transient server errors only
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
                    raise AppError(ErrorCode.LLM_OUTPUT_INVALID, "OpenAI declined to recommend a strategy", 502)
                return decode_model_json(message.get("content") or "")
        raise AppError(ErrorCode.LLM_UNAVAILABLE, f"OpenAI unavailable ({last})", 503)


class OllamaStrategyProvider:
    name = "ollama"

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.s = settings
        self.transport = transport
        self.model = settings.ollama_model

    async def recommend(self, brief: dict) -> dict:
        body = {"model": self.s.ollama_model, "stream": False, "format": strategy_json_schema(),
                "options": {"temperature": 0, "num_predict": MAX_TOKENS},
                "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                             {"role": "user", "content": brief_for_prompt(brief)}]}
        try:
            async with httpx.AsyncClient(timeout=self.s.ollama_timeout_seconds, transport=self.transport) as client:
                r = await client.post(f"{self.s.ollama_base_url}/api/chat", json=body)
        except httpx.TimeoutException:
            raise AppError(ErrorCode.LLM_UNAVAILABLE, f"Local model timed out after {self.s.ollama_timeout_seconds:g} s", 503)
        except httpx.HTTPError as e:
            raise AppError(ErrorCode.LLM_UNAVAILABLE, f"Local model unavailable ({type(e).__name__})", 503)
        if r.status_code != 200:
            raise AppError(ErrorCode.LLM_UNAVAILABLE, f"Ollama returned HTTP {r.status_code}", 503)
        try:
            content = r.json().get("message", {}).get("content", "")
        except ValueError:
            raise AppError(ErrorCode.LLM_OUTPUT_INVALID, "Unexpected Ollama response shape", 502)
        return decode_model_json(content)


class RulesStrategyProvider:
    """The deterministic strategy: the active profile's own zones for every room in the brief. Always available, so
    AI-guided placement works (as plain profile guidance) without any model."""
    name = "rules"
    model = None

    async def recommend(self, brief: dict) -> dict:
        from app.services.vastu_recommendations import rules_strategy  # (the profile reading lives with the service)

        return rules_strategy(brief)
