"""Prompt parsing orchestration: provider chain (OpenAI -> Ollama -> offline rules),
merge with form values and conflict detection (prompt never silently overwrites the form)."""
from __future__ import annotations

import copy
import time
from typing import Any, Literal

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
    # "prompt": the description fills the form (values the user typed are replaced but listed in
    # ``overridden`` so they can be restored); "form": typed values win and differences come back as conflicts
    prefer: Literal["prompt", "form"] = "prompt"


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
    # prefer="prompt": fields where the description replaced something the user had typed (form_value = old value)
    overridden: list[FieldConflict] = []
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
    "plot.shape", "building.floors", "building.parking", "building.parking_required", "building.house_type",
    "building.units_per_floor", "building.lift", "building.basement", "building.stair_type", "building.side_entrance",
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
    ("building.floors",), ("building.parking", "building.parking_required"), ("plot.shape",),
    ("building.house_type", "building.units_per_floor"), ("building.lift",), ("building.basement",),
    ("building.stair_type",), ("building.side_entrance",),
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


# Provenance of values the user did not type themselves: a new extraction may replace them silently.
REPLACEABLE = frozenset({"default", "inferred", "parsed_prompt", "parsed_rules"})


def merge(context: RequirementsInput | None, parsed: dict, sources: dict[str, str] | None = None,
          prefer: str = "form") -> tuple[RequirementsInput, list[FieldConflict], list[FieldConflict]]:
    """Combine form values (``context``) with values read from a description.

Returns ``(merged, conflicts, overridden)``. Values from defaults or an earlier extraction are always replaced.
    prefer="form": values the user typed win; differences come back as ``conflicts``.
    prefer="prompt" (what the Extract button sends): the description fills the form; values the user typed are
    replaced too and listed in ``overridden`` so the UI can offer "keep mine".
    ``sources`` overrides the provenance label per path (default ``parsed_prompt``).
    """
    sources = sources or {}
    ctx = context.model_dump() if context else RequirementsInput().model_dump()
    prov = dict(ctx.get("provenance") or {})
    conflicts: list[FieldConflict] = []
    overridden: list[FieldConflict] = []
    merged = ctx

    def typed(path: str) -> bool:
        """True when the current value is the user's own (not a default or a previous extraction)."""
        v = _get(ctx, path)
        if prov.get(path) in ("user_form", "confirmed"):
            return True
        if prov.get(path) in REPLACEABLE:
            return False
        if isinstance(v, bool):
            return False  # booleans only count when the user touched them
        return v not in (None, [], {})

    def same(fv, pv) -> bool:
        return fv == pv or (isinstance(fv, (int, float)) and isinstance(pv, (int, float)) and abs(fv - pv) < 1e-6)

    for path in SCALAR_FIELDS:
        pv = _get(parsed, path)
        if pv is None:
            continue
        if typed(path):
            fv = _get(ctx, path)
            if same(fv, pv):
                continue
            if prefer != "prompt":
                conflicts.append(FieldConflict(field=path, form_value=fv, prompt_value=pv))
                continue
            overridden.append(FieldConflict(field=path, form_value=fv, prompt_value=pv))
        _set(merged, path, pv)
        prov[path] = sources.get(path, "parsed_prompt")
    facing = _get(merged, "plot.facing")
    if (facing and _get(parsed, "plot.facing") == facing and _get(parsed, "plot.road_sides") is None
            and facing not in (merged["plot"].get("road_sides") or [])):
        merged["plot"]["road_sides"] = [facing]  # a new facing without roads mentioned: the road is on that side
        prov["plot.road_sides"] = "inferred"
    if _get(parsed, "plot.setbacks") is not None and (prefer == "prompt" or not typed("plot.setbacks")):
        merged["plot"]["setbacks_known"] = bool(_get(parsed, "plot.setbacks_known"))

    ctx_floors = {f["level"]: f for f in ctx.get("floors") or []}
    for pf in parsed.get("floors") or []:
        lvl = pf.get("level", 0)
        path = f"floors.{lvl}.rooms"
        cf = ctx_floors.get(lvl)
        new_rooms = pf.get("rooms") or []
        if cf and cf.get("rooms") and prov.get(path) not in REPLACEABLE:
            if _room_sig(cf["rooms"]) == _room_sig(new_rooms):
                continue
            if prefer != "prompt":
                conflicts.append(FieldConflict(field=path, form_value=cf["rooms"], prompt_value=new_rooms))
                continue
            overridden.append(FieldConflict(field=path, form_value=cf["rooms"], prompt_value=new_rooms))
        ctx_floors[lvl] = {**(cf or {}), "level": lvl, "rooms": new_rooms,
                           **{k: pf[k] for k in ("use", "same_as") if pf.get(k) is not None}}
        prov[path] = sources.get(path, "parsed_prompt")
    merged["floors"] = [ctx_floors[k] for k in sorted(ctx_floors)]
    merged["provenance"] = prov
    try:
        out = RequirementsInput.model_validate(merged)
    except ValidationError as e:
        raise AppError(ErrorCode.LLM_OUTPUT_INVALID, "Parsed requirements did not pass validation.", 422,
                       details=[{"loc": list(x["loc"]), "msg": x["msg"]} for x in e.errors()[:10]])
    return out, conflicts, overridden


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
    merged, conflicts, overridden = merge(req.context, data, {p: "parsed_rules" for p in filled}, req.prefer)
    fields = result.fields + [p for p in filled if p not in result.fields]
    return ParseResponse(provider=result.provider, model=result.model, llm_status=status, parsed=data, merged=merged,
                         extracted_fields=fields, filled_fields=filled, conflicts=conflicts, overridden=overridden,
                         notes=result.notes + notes)
