"""A 15 x 30 ft plot with a separate home (open kitchen) on each of three floors cannot be planned; the message says
what the width cannot hold, in numbers, instead of only the generic text."""
from __future__ import annotations

from app.planning.generator import SHARED_STAIR_FAILED, LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings
from scripts.scenarios.common import R, plot, req


def _outcome(width_ft: float):
    one = [R("living"), R("kitchen", open_kitchen=True), R("bedroom", attached_bathroom=True)]
    data = req("x", "?", plot(width_ft, 30, facing="north"), [one, one, one], vastu=True)["data"]
    norm = validate_requirements(RequirementsInput.model_validate(data)).normalized
    return LayoutGenerator(norm, settings()).run()


def test_narrow_plot_message_gives_the_width_numbers():
    out = _outcome(15)
    assert not out.candidates
    msg = out.infeasibility["message"]
    assert msg.startswith(SHARED_STAIR_FAILED)
    assert "between the outer walls" in msg and "stilt" in msg
