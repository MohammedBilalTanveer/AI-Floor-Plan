"""Typical room sizes and door pairs of real homes: aggregate statistics of the ResPlan dataset (priors.json).

Only percentiles and probabilities are stored, never plans (see priors_README.md for source, licence and method).
Used as a *prior*: a score of how ordinary a plan's room proportions are, and a tie-breaker for which room pairs
usually share a door. Never as a rule: the building-code style minimums stay in catalog.py.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

PRIORS_PATH = Path(__file__).with_name("priors.json")

# our room types -> ResPlan's (its "living" holds the dining space and the circulation too; it has no dining,
# lounge, study, pooja or utility class)
LIVING_LIKE = frozenset({"living", "dining", "family_lounge", "lobby", "passage"})
CORE = ("living", "bedroom", "bathroom", "kitchen")


def resplan_type(room_type: str) -> str | None:
    """The ResPlan room class of one of our room types, or None when ResPlan has no comparable class."""
    if room_type in LIVING_LIKE:
        return "living"
    if room_type in ("bedroom", "bathroom", "kitchen"):
        return room_type
    return None


@lru_cache
def load_priors() -> dict[str, Any]:
    return json.loads(PRIORS_PATH.read_text(encoding="utf-8"))


def _bhk(n_bedrooms: int) -> str:
    return "4bhk+" if n_bedrooms >= 4 else f"{max(1, n_bedrooms)}bhk"


def _area_bin(area_m2: float) -> str:
    return "<50" if area_m2 < 50 else "50-80" if area_m2 < 80 else "80-120" if area_m2 < 120 else ">120"


def band_for(n_bedrooms: int, area_m2: float | None = None) -> tuple[str, dict[str, Any]]:
    """(key, band) for a home: its bedroom count and (when known) its area; falls back to the bedroom count alone,
    then to all homes."""
    bands = load_priors()["bands"]
    candidates = []
    if n_bedrooms >= 1:
        if area_m2 is not None:
            candidates.append(f"{_bhk(n_bedrooms)}|{_area_bin(area_m2)}")
        candidates.append(f"{_bhk(n_bedrooms)}|all")
    candidates.append("all")
    for key in candidates:
        if key in bands:
            return key, bands[key]
    raise KeyError("priors.json has no usable band")  # pragma: no cover (the 'all' band always exists)


def pair_key(a: str, b: str) -> str:
    return "|".join(sorted((a, b)))


def door_prob(band: dict[str, Any], type_a: str, type_b: str) -> float | None:
    """Share of homes of the band with a door (or opening) between a room of ``type_a`` and one of ``type_b`` (our room
    types; None when ResPlan has no class for one of them). Pairs not seen in 1 % of the homes give 0."""
    a, b = resplan_type(type_a), resplan_type(type_b)
    if a is None or b is None or a == b:
        return None
    key = pair_key(a, b)
    return max(band["door_prob"].get(key, 0.0), band["open_prob"].get(key, 0.0))


def share_distance(shares: dict[str, float], medians: dict[str, float]) -> float:
    """Normalised Wasserstein-1 distance (0 = identical, 1 = nothing in common) between a plan's room-area shares and the
    typical ones. Over the room classes present in both (renormalised to add up to 1 each) with the 0/1 ground metric
    between classes, W1 is the total variation distance: half the sum of the absolute share differences."""
    common = [t for t in CORE if shares.get(t, 0.0) > 0 and medians.get(t, 0.0) > 0]
    if len(common) < 2:
        return 0.0
    ps = sum(shares[t] for t in common)
    ms = sum(medians[t] for t in common)
    return 0.5 * sum(abs(shares[t] / ps - medians[t] / ms) for t in common)
