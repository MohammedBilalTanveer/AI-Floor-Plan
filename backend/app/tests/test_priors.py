"""Room-size and door priors from ResPlan aggregates (domain/priors.py, priors.json), the realism score and the
door-pair ranking prior."""
from __future__ import annotations

import json
import re

import pytest

from app.domain import priors as P
from app.planning import prerank
from app.planning import scoring as S
from app.planning.tree import Leaf, Split
from app.services.requirements import validate_requirements
from app.tests.conftest import generate, make_input


def _sorted(x) -> bool:
    return all(a <= b for a, b in zip(x, x[1:]))


def test_priors_file_is_aggregate_only_and_sane():
    doc = P.load_priors()
    text = P.PRIORS_PATH.read_text(encoding="utf-8")
    assert "all" in doc["bands"] and len(doc["bands"]) >= 6
    for key, band in doc["bands"].items():
        assert band["n"] >= 200, key
        for t, room in band["rooms"].items():
            assert _sorted(room["area"]) and _sorted(room["short"]) and _sorted(room["aspect"]), (key, t)
            if "core_share" in room:
                assert _sorted(room["core_share"]), (key, t)
            assert room["area"][1] > 0.5
        for table in ("door_prob", "open_prob", "wall_prob", "front_door_to"):
            assert all(0 < v <= 1 for v in band[table].values()), (key, table)
    # nothing a plan could be rebuilt from: no ids, no coordinates, no geometry keys
    assert not re.search(r'"(id|ids|coords?|coordinates|geometry|polygon|wkb)"', text)
    assert doc["source"].startswith("ResPlan (aggregates only)")


def test_band_for_falls_back():
    assert P.band_for(2, 70.0)[0] == "2bhk|50-80"
    assert P.band_for(2, 20.0)[0] == "2bhk|all"  # no band under 50 m2 with 200 homes
    assert P.band_for(0)[0] == "all"
    assert P.band_for(7, 300.0)[0].startswith("4bhk+")


def test_door_prob_knows_the_obvious_pairs():
    _, band = P.band_for(2, 90.0)
    assert P.door_prob(band, "bathroom", "bedroom") >= 0.3
    assert P.door_prob(band, "kitchen", "dining") >= 0.3  # dining counts as ResPlan's living
    assert P.door_prob(band, "kitchen", "bedroom") <= 0.05
    assert P.door_prob(band, "pooja", "bedroom") is None  # no ResPlan class
    assert P.door_prob(band, "dining", "living") is None  # the same class


def test_share_distance_bounds():
    typical = {"living": 0.36, "bedroom": 0.42, "bathroom": 0.10, "kitchen": 0.11}
    assert P.share_distance(typical, typical) == pytest.approx(0.0)
    lopsided = {"living": 0.9, "bedroom": 0.05, "bathroom": 0.02, "kitchen": 0.03}
    d = P.share_distance(lopsided, typical)
    assert 0.3 < d <= 1.0


def _home():
    out = generate(make_input())
    assert out.candidates
    return out.candidates[0].plan


def test_realism_component_bounds():
    plan = _home()
    rr = S.realism(plan)
    assert rr is not None
    score, expl = rr
    assert 0.0 <= score <= 100.0
    assert expl.startswith("Room sizes compared with typical homes of this size")
    # a living room three times as big (only the copy's areas, as the score input) looks less like a real home
    big = plan.model_copy(deep=True)
    for fl in big.floors:
        for r in fl.rooms:
            if r.type == "living":
                r.clear_area_m2 *= 3
    big_score, _ = S.realism(big)
    assert 0.0 <= big_score < score


def test_realism_is_a_score_component_when_weighted(monkeypatch):
    out = generate(make_input())
    c = out.candidates[0]
    monkeypatch.setattr(S, "REALISM_WEIGHT", 0.05)
    from app.planning.scoring import score_candidate

    scored = score_candidate(c.plan, c.validation, c.vastu, make_input().preferences)
    comp = next(x for x in scored.components if x.key == "realism")
    assert comp.weight == 0.05 and 0 <= comp.score <= 100
    monkeypatch.setattr(S, "REALISM_WEIGHT", 0.0)
    plain = score_candidate(c.plan, c.validation, c.vastu, make_input().preferences)
    assert all(x.key != "realism" for x in plain.components)


def _rooms(*types):
    norm = validate_requirements(make_input(floors=[{"level": 0, "rooms": [{"type": t} for t in types]}])).normalized
    return {r.id: r for r in norm.floors[0].rooms}


def test_adjacency_prior_prefers_usual_pairs():
    rooms = _rooms("living", "kitchen", "bedroom", "bathroom")
    ids = {r.type: r.id for r in rooms.values()}
    usual = Split("u", [Leaf(ids["living"]), Split("v", [Leaf(ids["bedroom"]), Leaf(ids["bathroom"])])])
    odd = Split("u", [Leaf(ids["kitchen"]), Leaf(ids["bedroom"])])
    assert prerank.adjacency_prior(usual, rooms) > 0
    assert prerank.adjacency_prior(odd, rooms) < 0
    assert -1.0 <= prerank.adjacency_prior(usual, rooms) <= 1.0


def test_adjacency_prior_weight_is_a_tie_breaker():
    import app.planning.generator as G

    assert G.ADJ_RANK <= 0.1  # the Vastu estimate spans -1..1 (range 2): at most 5 % of it
