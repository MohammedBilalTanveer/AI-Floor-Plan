"""Provider-neutral requirement-parser interface.

Parsers only *extract* requirements from text. They return an untrusted
candidate payload which the caller validates against ``RequirementsInput``.
They never produce coordinates or geometry.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class ParseResult:
    data: dict  # partial RequirementsInput payload (user units)
    fields: list[str] = field(default_factory=list)  # dotted paths extracted from the prompt
    notes: list[str] = field(default_factory=list)  # inferences / dropped values, shown to the user
    provider: str = "rules"
    model: str | None = None
    prompt_version: str | None = None


class RequirementParser(Protocol):
    name: str

    async def parse_requirements(self, prompt: str, context: dict) -> ParseResult:
        ...
