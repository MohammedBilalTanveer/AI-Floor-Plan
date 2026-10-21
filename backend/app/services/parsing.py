"""Prompt parsing orchestration: provider chain (OpenAI -> Ollama -> offline rules),
merge with form values and conflict detection (prompt never silently overwrites the form)."""
from __future__ import annotations

import copy
import time
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from app.ai.base import ParseResult
from app.ai.ollama import OllamaRequirementParser
from app.ai.openai_parser import OpenAIRequirementParser
from app.ai.rules_parser import RulesRequirementParser, parse_rules
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger
from app.schemas.requirements import RequirementsInput

log = get_logger("parsing")


class ParseRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=4000)
    context: RequirementsInput | None = None


class FieldConflict(BaseModel):
    field: str
    form_value: Any
    prompt_value: Any


class ParseResponse(BaseModel):
    provider: str
    model: str | None = None
    llm_status: str  # used | unavailable_fallback | disabled | invalid_output_fallback
    parsed: dict
    merged: RequirementsInput
    extracted_fields: list[str]
    filled_fields: list[str] = []  # left empty by the AI, filled by the offline parser
    conflicts: list[FieldConflict]
    notes: list[str]


def _get(d: dict, path: str) -> Any:
    cur: Any = d
    for p in path.split("."):
        if not isinstance(cur, dict) or p not in cur:
            return None
        cur = cur[p]
    return cur


def _set(d: dict, path: str, value: Any) -> None:
    parts = path.split(".")
    cur = d
    for p in parts[:-1]:
        cur = cur.setdefault(p, {})
    cur[parts[-1]] = value


SCALAR_FIELDS = [
    "plot.width", "plot.length", "plot.unit", "plot.facing", "plot.road_sides", "plot.stated_area", "plot.setbacks",
    "building.floors", "building.parking", "building.parking_required",
    "preferences.vastu_enabled", "preferences.vastu_strength", "preferences.ventilation_priority",
]


def _room_sig(rooms: list[dict]) -> dict:
    out: dict[str, int] = {}
    for r in rooms:
        out[r["type"]] = out.get(r["type"], 0) + int(r.get("count", 1))
    return out


# Fields that only make sense together are gap-filled as a unit, so an AI value is never
# paired with an offline-parser value (e.g. AI width + rules length).
FILL_GROUPS: list[tuple[str, ...]] = [
    ("plot.width", "plot.length"), ("plot.unit",), ("plot.facing",), ("plot.road_sides",), ("plot.stated_area",),
    ("plot.setbacks", "plot.setbacks_known"),
    ("building.floors",), ("building.parking", "building.parking_required"),
    ("preferences.vastu_enabled",), ("preferences.vastu_strength",), ("preferences.ventilation_priority",),
]


def fill_gaps(ai: dict, rules: dict) -> tuple[dict, list[str]]:
    """Fill fields the AI left empty with the offline parser's values. AI values always win."""
    out = copy.deepcopy(ai)
    filled: list[str] = []
    for group in FILL_GROUPS:
        if _get(rules, group[0]) is None or any(_get(out, p) is not None for p in group):
            continue
        for p in group:
            v = _get(rules, p)
            if v is not None:
                _set(out, p, copy.deepcopy(v))
                filled.append(p)
    ai_levels = {f.get("level") for f in out.get("floors") or []}
    for f in rules.get("floors") or []:
        if f.get("level") not in ai_levels:  # whole floors only: never mix two room lists
            out.setdefault("floors", []).append(copy.deepcopy(f))
            filled.append(f"floors.{f.get('level')}.rooms")
    return out, filled


def merge(context: RequirementsInput | None, parsed: dict,
          sources: dict[str, str] | None = None) -> tuple[RequirementsInput, list[FieldConflict]]:
    """``sources`` overrides the provenance label per path (default ``parsed_prompt``)."""
    sources = sources or {}
    ctx = context.model_dump() if context else RequirementsInput().model_dump()
    prov = dict(ctx.get("provenance") or {})
    conflicts: list[FieldConflict] = []
    merged = ctx

    def form_has(path: str) -> bool:
        v = _get(ctx, path)
        if prov.get(path) in ("user_form", "confirmed"):
            return True
        if prov.get(path) in ("default", "inferred"):
            return False  # pre-filled values never block what the user actually described
        if isinstance(v, bool):
            return False  # booleans only count when the user touched them
        return v not in (None, [], {})

    for path in SCALAR_FIELDS:
        pv = _get(parsed, path)
        if pv is None:
            continue
        if form_has(path):
            fv = _get(ctx, path)
            same = fv == pv or (isinstance(fv, (int, float)) and isinstance(pv, (int, float)) and abs(fv - pv) < 1e-6)
            if not same:
                conflicts.append(FieldConflict(field=path, form_value=fv, prompt_value=pv))
            continue
        _set(merged, path, pv)
        prov[path] = sources.get(path, "parsed_prompt")
    if _get(parsed, "plot.setbacks") is not None and not form_has("plot.setbacks"):
        merged["plot"]["setbacks_known"] = bool(_get(parsed, "plot.setbacks_known"))

    ctx_floors = {f["level"]: f for f in ctx.get("floors") or []}
    for pf in parsed.get("floors") or []:
        lvl = pf.get("level", 0)
        cf = ctx_floors.get(lvl)
        if cf and cf.get("rooms"):
            if _room_sig(cf["rooms"]) != _room_sig(pf.get("rooms") or []):
                conflicts.append(FieldConflict(field=f"floors.{lvl}.rooms", form_value=cf["rooms"],
                                               prompt_value=pf.get("rooms")))
            continue
        ctx_floors[lvl] = {"level": lvl, "rooms": pf.get("rooms") or []}
        prov[f"floors.{lvl}.rooms"] = sources.get(f"floors.{lvl}.rooms", "parsed_prompt")
    merged["floors"] = [ctx_floors[k] for k in sorted(ctx_floors)]
    merged["provenance"] = prov
    try:
        return RequirementsInput.model_validate(merged), conflicts
    except ValidationError as e:
        raise AppError(ErrorCode.LLM_OUTPUT_INVALID, "Parsed requirements did not pass validation.", 422,
                       details=[{"loc": list(x["loc"]), "msg": x["msg"]} for x in e.errors()[:10]])


def _sanitize(data: dict) -> tuple[dict, list[str]]:
    """Drop parts of an untrusted payload that fail the schema, keep the rest."""
    notes: list[str] = []
    clean: dict = {}
    for key in ("plot", "building", "preferences"):
        part = data.get(key)
        if not isinstance(part, dict):
            continue
        ok: dict = {}
        for k, v in part.items():
            try:
                RequirementsInput.model_validate({key: {k: v}})
                ok[k] = v
            except ValidationError:
                notes.append(f"Ignored unsupported value {key}.{k}={v!r}.")
        if ok:
            clean[key] = ok
    floors = []
    for f in data.get("floors") or []:
        try:
            RequirementsInput.model_validate({"floors": [f]})
            floors.append(f)
        except ValidationError:
            notes.append(f"Ignored an unreadable room list for level {f.get('level') if isinstance(f, dict) else '?'}.")
    if floors:
        clean["floors"] = floors
    return clean, notes


_availability: dict = {"t": 0.0, "ok": False}


async def _ollama_up(parser: OllamaRequirementParser) -> bool:
    """Cheap cached probe so an offline model doesn't cost a full request timeout on every parse."""
    now = time.monotonic()
    if now - _availability["t"] > 20:
        _availability["ok"] = await parser.available()
        _availability["t"] = now
    return _availability["ok"]


LABELS = {"openai": "OpenAI", "ollama": "Local Ollama model"}


def make_parser(name: str, settings: Settings):
    """Provider factory (patched in tests)."""
    return OpenAIRequirementParser(settings) if name == "openai" else OllamaRequirementParser(settings)


async def provider_ready(name: str, parser) -> str | None:
    """None when the provider can be tried, else a short reason to skip it (no network cost for OpenAI)."""
    if name == "openai":
        return None if parser.configured() else "no OPENAI_API_KEY configured"
    return None if await _ollama_up(parser) else "not running"


async def run_chain(prompt: str, settings: Settings) -> tuple[ParseResult, str, list[str]]:
    """Try each configured LLM in order (default: OpenAI, then Ollama), then the offline rules parser."""
    notes: list[str] = []
    invalid_output = False
    for name in settings.llm_chain:
        parser = make_parser(name, settings)
        reason = await provider_ready(name, parser)
        if reason:
            notes.append(f"{LABELS[name]} skipped: {reason}.")
            continue
        try:
            result = await parser.parse_requirements(prompt, {})
            return result, "used", notes
        except AppError as e:  # messages are key-free by construction
            log.info("llm provider %s failed: %s", name, e.code.value)
            invalid_output = invalid_output or e.code == ErrorCode.LLM_OUTPUT_INVALID
            notes.append(f"{LABELS[name]} failed ({e.message}); trying the next option.")
    result = await RulesRequirementParser().parse_requirements(prompt, {})
    if not settings.llm_chain:
        return result, "disabled", []
    notes.append("No AI model was available, so the offline rule-based parser was used.")
    return result, "invalid_output_fallback" if invalid_output else "unavailable_fallback", notes


async def parse_prompt(req: ParseRequest, settings: Settings) -> ParseResponse:
    prompt = req.prompt.strip()[: settings.max_prompt_chars]
    result, status, chain_notes = await run_chain(prompt, settings)
    result.notes[:0] = chain_notes
    data, notes = _sanitize(result.data)
    filled: list[str] = []
    if status == "used":  # an AI answered: let the deterministic parser fill only what it left empty
        rules_data, _ = _sanitize(parse_rules(prompt).data)
        data, filled = fill_gaps(data, rules_data)
        if filled:
            notes.append(f"The AI left {len(filled)} field(s) empty; filled from the offline parser: "
                         f"{', '.join(filled)}. Please check them.")
    merged, conflicts = merge(req.context, data, {p: "parsed_rules" for p in filled})
    fields = result.fields + [p for p in filled if p not in result.fields]
    return ParseResponse(provider=result.provider, model=result.model, llm_status=status, parsed=data, merged=merged,
                         extracted_fields=fields, filled_fields=filled, conflicts=conflicts, notes=result.notes + notes)
