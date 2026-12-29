"""Which plans are shown: at most 4, best first, close to the best, and genuinely different."""
from app.planning.selection import (LEAD_NOTE, NEAR_TIE, NEAR_TIE_HIGH, SCORE_WINDOW, VASTU_TIE_MARGIN, similarity,
                                    vastu_tier)


def _check(outcome):
    cands = [c for c in outcome.candidates if c.group == "main"]
    assert 1 <= len(cands) <= 4
    # strict Vastu: options that break fewer Vastu placements always come first; within a tier, best score first
    tiers = [vastu_tier(c) for c in cands]
    assert tiers == sorted(tiers)
    cands = [c for c in cands if vastu_tier(c) == tiers[0]]
    scores = [c.score.total for c in cands]
    assert scores[1:] == sorted(scores[1:], reverse=True)
    if scores[0] < max(scores):  # a near-tie promoted for clearly better Vastu, and it says so
        # (the tie widens with the Vastu lead: NEAR_TIE per VASTU_TIE_MARGIN points of Vastu, up to NEAR_TIE_HIGH)
        assert max(scores) - scores[0] <= NEAR_TIE_HIGH and cands[0].highlights[0] == LEAD_NOTE
        assert all(cands[0].vastu.score - c.vastu.score >= VASTU_TIE_MARGIN for c in cands
                   if c.score.total > scores[0])
    everyone = outcome.candidates
    assert [c.rank for c in everyone] == list(range(1, len(everyone) + 1))
    main = [c for c in everyone if c.group == "main"]
    alts = [c for c in everyone if c.group == "alternative"]
    assert everyone == main + alts  # alternatives (better layout, Vastu not fully met) come after the options
    assert [c.label for c in main] == [f"Option {chr(65 + i)}" for i in range(len(main))]
    assert [c.label for c in alts] == [f"Alternative {i + 1}" for i in range(len(alts))]
    assert all(vastu_tier(c) > 0 for c in alts) and len(alts) <= 2
    if len(cands) > 2:
        assert all(s >= scores[0] - SCORE_WINDOW for s in scores)
    for i, a in enumerate(everyone):
        for b in everyone[i + 1:]:
            assert similarity(a, b) < 1.0


def test_single_floor_options(single_floor_outcome):
    _check(single_floor_outcome)


def test_two_floor_options(two_floor_outcome):
    _check(two_floor_outcome)
