"""Which plans are shown: at most 4, best first, close to the best, and genuinely different."""
from app.planning.selection import LEAD_NOTE, NEAR_TIE, SCORE_WINDOW, VASTU_TIE_MARGIN, similarity


def _check(outcome):
    cands = outcome.candidates
    assert 1 <= len(cands) <= 4
    scores = [c.score.total for c in cands]
    assert scores[1:] == sorted(scores[1:], reverse=True)
    if scores[0] < max(scores):  # a near-tie promoted for clearly better Vastu, and it says so
        assert max(scores) - scores[0] <= NEAR_TIE and cands[0].highlights[0] == LEAD_NOTE
        assert all(cands[0].vastu.score - c.vastu.score >= VASTU_TIE_MARGIN for c in cands
                   if c.score.total > scores[0])
    assert [c.rank for c in cands] == list(range(1, len(cands) + 1))
    assert [c.label for c in cands] == [f"Option {chr(65 + i)}" for i in range(len(cands))]
    if len(cands) > 2:
        assert all(s >= scores[0] - SCORE_WINDOW for s in scores)
    for i, a in enumerate(cands):
        for b in cands[i + 1:]:
            assert similarity(a, b) < 1.0


def test_single_floor_options(single_floor_outcome):
    _check(single_floor_outcome)


def test_two_floor_options(two_floor_outcome):
    _check(two_floor_outcome)
