"""The seed library: standard Indian plans as slicing trees with relative sizes (``app/planning/seeds/*.json``).

A seed is only a *proposal* of an arrangement (which room sits beside which, in the local road frame); the CP-SAT sizer
sizes it to the plot (``retarget.seed_variants``). Seeds are drawn by us from common practice, never copied from a
dataset or the internet. A seed is used only once a person has approved it (``approved_by`` filled); for measuring, the
environment variable ``PLANWRIGHT_SEEDS_INCLUDE_UNAPPROVED=1`` includes the unapproved ones (default: off).
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

SEEDS_DIR = Path(__file__).parent
ENV_INCLUDE_UNAPPROVED = "PLANWRIGHT_SEEDS_INCLUDE_UNAPPROVED"
ROADS = ("north", "east", "south", "west")

# role types a seed tree may name (``type`` or ``type:qualifier``): rooms of the brief, or rooms the planner adds
BRIEF_TYPES = frozenset({"living", "dining", "kitchen", "pooja", "utility", "store", "study", "family_lounge", "parking",
                         "staircase", "bedroom", "bath"})
AUTO_TYPES = frozenset({"passage", "verandah"})
ROLE_TYPES = BRIEF_TYPES | AUTO_TYPES


class SeedError(ValueError):
    """A seed file that cannot be used (the loader logs and skips it; tests load it strictly)."""


@dataclass(frozen=True)
class Seed:
    id: str
    title: str
    road: str
    min_front_mm: float
    max_front_mm: float
    min_depth_mm: float
    max_depth_mm: float
    floors: tuple[int, ...]
    program: dict[str, Any]
    tree: dict[str, Any]
    upper_program: dict[str, Any] = field(default_factory=dict)
    upper_tree: dict[str, Any] | None = None
    mirror_ok: bool = False
    notes: str = ""
    approved_by: str = ""
    approved_on: str = ""
    nominal_ft: tuple[float, float] | None = None  # (front, depth) of the plot it was drawn for, for the preview
    nominal_setbacks_ft: tuple[float, float, float, float] | None = None  # (front, rear, left, right) of that plot, when the
    # seed was drawn on a footprint smaller than the plot (its size range is then in footprint terms)

    @property
    def approved(self) -> bool:
        return bool(self.approved_by.strip())


def role_type(role: str) -> str:
    return role.split(":", 1)[0]


def tree_roles(node: dict[str, Any]) -> list[str]:
    if "room" in node:
        return [node["room"]]
    return [r for c in node["children"] for r in tree_roles(c)]


def _check_node(node: dict[str, Any], where: str) -> None:
    if "room" in node:
        if role_type(node["room"]) not in ROLE_TYPES:
            raise SeedError(f"{where}: unknown room role {node['room']!r}")
        return
    if node.get("split") not in ("u", "v") or not node.get("children"):
        raise SeedError(f"{where}: a node needs 'room' or 'split' (u|v) with children")
    for c in node["children"]:
        _check_node(c, where)


def parse_seed(data: dict[str, Any], source: str = "") -> Seed:
    try:
        floors = data.get("floors", 1)
        floors = (floors,) if isinstance(floors, int) else tuple(int(f) for f in floors)
        seed = Seed(
            id=str(data["id"]), title=str(data.get("title", data["id"])), road=str(data["road"]),
            min_front_mm=float(data["min_front_mm"]), max_front_mm=float(data["max_front_mm"]),
            min_depth_mm=float(data["min_depth_mm"]), max_depth_mm=float(data["max_depth_mm"]),
            floors=floors, program=dict(data.get("program", {})), tree=data["tree"],
            upper_program=dict(data.get("upper_program", {})), upper_tree=data.get("upper_tree"),
            mirror_ok=bool(data.get("mirror_ok", False)), notes=str(data.get("notes", "")),
            approved_by=str(data.get("approved_by", "") or ""), approved_on=str(data.get("approved_on", "") or ""),
            nominal_ft=tuple(data["nominal_ft"]) if data.get("nominal_ft") else None,  # type: ignore[arg-type]
            nominal_setbacks_ft=tuple(data["nominal_setbacks_ft"]) if data.get("nominal_setbacks_ft") else None)  # type: ignore[arg-type]
    except KeyError as e:
        raise SeedError(f"{source}: missing field {e}") from e
    if seed.road not in ROADS:
        raise SeedError(f"{source}: road must be one of {ROADS}")
    if not (0 < seed.min_front_mm <= seed.max_front_mm and 0 < seed.min_depth_mm <= seed.max_depth_mm):
        raise SeedError(f"{source}: bad size range")
    _check_node(seed.tree, source)
    if seed.upper_tree is not None:
        _check_node(seed.upper_tree, source)
    return seed


def load_seed_file(path: Path) -> Seed:
    """One seed file, strictly (raises ``SeedError`` when it cannot be used)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SeedError(f"{path.name}: {e}") from e
    return parse_seed(data, path.name)


def include_unapproved() -> bool:
    return os.environ.get(ENV_INCLUDE_UNAPPROVED, "").strip().lower() in ("1", "true", "yes", "on")


@lru_cache(maxsize=16)
def _load_dir(directory: str) -> tuple[Seed, ...]:
    out: list[Seed] = []
    for path in sorted(Path(directory).glob("*.json")):
        try:
            out.append(load_seed_file(path))
        except SeedError as e:
            log.warning("seed skipped: %s", e)
    return tuple(out)


def load_seeds(directory: Path | str | None = None, unapproved: bool | None = None) -> list[Seed]:
    """The seeds a generation may use: approved ones only, unless ``unapproved`` (default: the environment variable
    ``PLANWRIGHT_SEEDS_INCLUDE_UNAPPROVED``) lets the unapproved ones in too (measuring and previews)."""
    allow = include_unapproved() if unapproved is None else unapproved
    seeds = _load_dir(str(directory or SEEDS_DIR))
    return [s for s in seeds if allow or s.approved]
