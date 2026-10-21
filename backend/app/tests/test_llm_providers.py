"""OpenAI parser (mocked HTTP) and the OpenAI -> Ollama -> rules fallback chain. No network, no real key."""
import asyncio
import json

import httpx
import pytest

from app.ai.base import ParseResult
from app.ai.openai_parser import OpenAIRequirementParser
from app.core.errors import AppError, ErrorCode
from app.services import parsing

from .conftest import settings

KEY = "sk-test-secret-123"
PROMPT = "30 x 40 ft plot, east facing, 2bhk, vastu"


def completion(content: dict | str, status: int = 200) -> httpx.Response:
    body = content if isinstance(content, str) else json.dumps(content)
    return httpx.Response(status, json={"choices": [{"message": {"role": "assistant", "content": body}}]})


def run(coro):
    return asyncio.run(coro)


def test_openai_parses_and_guards_numbers():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        return completion({"plot": {"width": 30, "length": 45, "unit": "ft", "facing": "east"}})

    p = OpenAIRequirementParser(settings(openai_api_key=KEY), transport=httpx.MockTransport(handler))
    r = run(p.parse_requirements(PROMPT, {}))
    assert r.provider == "openai" and r.model == "gpt-4.1-mini"
    assert r.data["plot"] == {"width": 30, "unit": "ft", "facing": "east"}  # 45 is not in the text
    assert any("length=45" in n for n in r.notes)
    assert seen["auth"] == f"Bearer {KEY}"
    assert seen["body"]["temperature"] == 0
    assert seen["body"]["response_format"]["type"] == "json_schema"


def test_openai_bad_key_is_not_retried_and_not_leaked():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    p = OpenAIRequirementParser(settings(openai_api_key=KEY), transport=httpx.MockTransport(handler))
    with pytest.raises(AppError) as e:
        run(p.parse_requirements(PROMPT, {}))
    assert e.value.code == ErrorCode.LLM_UNAVAILABLE and len(calls) == 1
    assert KEY not in e.value.message


def test_openai_retries_transient_errors_once():
    responses = iter([httpx.Response(503), completion({"building": {"floors": 2}})])
    p = OpenAIRequirementParser(settings(openai_api_key=KEY), transport=httpx.MockTransport(lambda r: next(responses)))
    assert run(p.parse_requirements(PROMPT, {})).data == {"building": {"floors": 2}}


def test_openai_timeout_is_not_retried():
    calls = []

    def handler(req):
        calls.append(1)
        raise httpx.ReadTimeout("slow", request=req)

    p = OpenAIRequirementParser(settings(openai_api_key=KEY), transport=httpx.MockTransport(handler))
    with pytest.raises(AppError) as e:
        run(p.parse_requirements(PROMPT, {}))
    assert e.value.code == ErrorCode.LLM_UNAVAILABLE and "timed out" in e.value.message and len(calls) == 1


def test_default_ollama_timeout():
    assert settings().ollama_timeout_seconds == 60


def test_openai_invalid_json_is_output_error():
    p = OpenAIRequirementParser(settings(openai_api_key=KEY), transport=httpx.MockTransport(lambda r: completion("not json")))
    with pytest.raises(AppError) as e:
        run(p.parse_requirements(PROMPT, {}))
    assert e.value.code == ErrorCode.LLM_OUTPUT_INVALID


def test_settings_chain_and_secret():
    s = settings(llm_provider="OpenAI, ollama", openai_api_key=KEY)
    assert s.llm_chain == ["openai", "ollama"]
    assert KEY not in repr(s) and KEY not in str(s.model_dump())
    assert settings(llm_provider="rules").llm_chain == []
    with pytest.raises(ValueError):
        settings(llm_provider="openai,gemini")


class FakeParser:
    def __init__(self, name, outcome, ready=True):
        self.name, self.outcome, self.ready = name, outcome, ready

    def configured(self):
        return self.ready

    async def available(self):
        return self.ready

    async def parse_requirements(self, prompt, context):
        if isinstance(self.outcome, AppError):
            raise self.outcome
        return ParseResult(data=self.outcome, provider=self.name, model=f"{self.name}-model")


@pytest.fixture
def fake_chain(monkeypatch):
    def install(openai, ollama):
        monkeypatch.setattr(parsing, "make_parser", lambda name, s: {"openai": openai, "ollama": ollama}[name])

        async def up(parser):
            return parser.ready
        monkeypatch.setattr(parsing, "_ollama_up", up)
    return install


def test_chain_prefers_openai(fake_chain):
    fake_chain(FakeParser("openai", {"plot": {"width": 30}}), FakeParser("ollama", {"plot": {"width": 99}}))
    r, status, notes = run(parsing.run_chain(PROMPT, settings(llm_provider="openai,ollama")))
    assert r.provider == "openai" and status == "used" and not notes


def test_chain_falls_back_to_ollama_when_openai_fails(fake_chain):
    fake_chain(FakeParser("openai", AppError(ErrorCode.LLM_UNAVAILABLE, "OpenAI unavailable (HTTP 503)", 503)),
               FakeParser("ollama", {"plot": {"width": 30}}))
    r, status, notes = run(parsing.run_chain(PROMPT, settings(llm_provider="openai,ollama")))
    assert r.provider == "ollama" and status == "used"
    assert any("OpenAI failed" in n for n in notes)


def test_chain_skips_unconfigured_openai(fake_chain):
    fake_chain(FakeParser("openai", {"plot": {}}, ready=False), FakeParser("ollama", {"plot": {"width": 30}}))
    r, _, notes = run(parsing.run_chain(PROMPT, settings(llm_provider="openai,ollama")))
    assert r.provider == "ollama" and any("OpenAI skipped" in n for n in notes)


def test_chain_ends_with_rules(fake_chain):
    fake_chain(FakeParser("openai", AppError(ErrorCode.LLM_OUTPUT_INVALID, "bad json", 502)),
               FakeParser("ollama", {}, ready=False))
    r, status, notes = run(parsing.run_chain(PROMPT, settings(llm_provider="openai,ollama")))
    assert r.provider == "rules" and status == "invalid_output_fallback"
    assert r.data["plot"]["width"] == 30
    assert notes[-1].startswith("No AI model was available")


def test_fill_gaps_never_overrides_ai_and_keeps_groups_whole():
    ai = {"plot": {"width": 30, "facing": "west"}, "floors": [{"level": 0, "rooms": [{"type": "living"}]}]}
    rules = {"plot": {"width": 30, "length": 40, "unit": "ft", "facing": "east"},
             "building": {"parking": True, "parking_required": False},
             "floors": [{"level": 0, "rooms": [{"type": "kitchen"}]}, {"level": 1, "rooms": [{"type": "bedroom"}]}]}
    out, filled = parsing.fill_gaps(ai, rules)
    assert out["plot"]["facing"] == "west"            # AI value wins
    assert "length" not in out["plot"]                # width came from the AI, so the pair is not mixed
    assert out["plot"]["unit"] == "ft"
    assert out["building"] == {"parking": True, "parking_required": False}
    assert out["floors"][0]["rooms"] == [{"type": "living"}]  # AI room list untouched
    assert out["floors"][1] == {"level": 1, "rooms": [{"type": "bedroom"}]}
    assert set(filled) == {"plot.unit", "building.parking", "building.parking_required", "floors.1.rooms"}
    assert ai == {"plot": {"width": 30, "facing": "west"}, "floors": [{"level": 0, "rooms": [{"type": "living"}]}]}


def test_parse_prompt_labels_filled_fields(fake_chain):
    # AI read everything except the unit (as gpt-4.1-mini did live)
    ai = {"plot": {"width": 30, "length": 40, "facing": "north", "road_sides": ["north"]}}
    fake_chain(FakeParser("openai", ai), FakeParser("ollama", {}, ready=False))
    req = parsing.ParseRequest(prompt="Our plot is 30 by 40 feet with the road on the north side.")
    r = run(parsing.parse_prompt(req, settings(llm_provider="openai,ollama")))
    assert r.provider == "openai" and r.filled_fields == ["plot.unit"]
    assert r.merged.plot.unit == "ft" and r.merged.plot.width == 30
    assert r.merged.provenance["plot.unit"] == "parsed_rules"
    assert r.merged.provenance["plot.width"] == "parsed_prompt"
    assert any("filled from the offline parser" in n for n in r.notes)


def test_no_gap_filling_when_rules_already_answered():
    req = parsing.ParseRequest(prompt="30 x 40 ft east facing")
    r = run(parsing.parse_prompt(req, settings(llm_provider="rules")))
    assert r.filled_fields == [] and "parsed_rules" not in r.merged.provenance.values()


def test_chain_disabled_uses_rules_silently():
    r, status, notes = run(parsing.run_chain(PROMPT, settings(llm_provider="rules")))
    assert r.provider == "rules" and status == "disabled" and notes == []
