from __future__ import annotations

import pytest

from app.core.config import Settings
from app.planning.generator import LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements


def make_input(**over) -> RequirementsInput:
    base = {
        "plot": {"width": 30, "length": 40, "unit": "ft", "facing": "east", "road_sides": ["east"]},
        "building": {"floors": 1, "parking": False},
        "floors": [{"level": 0, "rooms": [
            {"type": "living"}, {"type": "kitchen"}, {"type": "dining"},
            {"type": "bedroom", "count": 2}, {"type": "bathroom", "count": 2}]}],
        "preferences": {"vastu_enabled": True},
        "confirmed_assumptions": ["provisional_footprint"],
    }
    for k, v in over.items():
        base[k] = v
    return RequirementsInput.model_validate(base)


def settings(**kw) -> Settings:
    # never pick up a developer's real OPENAI_API_KEY from .env in tests
    base = {"database_url": "sqlite:///:memory:", "llm_provider": "rules", "generation_workers": 2, "openai_api_key": None,
            "auth_store": "memory", "jwt_secret": "test-secret-" + "x" * 40, "google_client_id": None}
    return Settings(**{**base, **kw})


def generate(inp: RequirementsInput, **kw):
    v = validate_requirements(inp)
    assert v.status == "ok", (v.questions, v.findings)
    return LayoutGenerator(v.normalized, settings(**kw)).run()


@pytest.fixture(scope="session")
def single_floor_outcome():
    return generate(make_input())


@pytest.fixture(scope="session")
def two_floor_outcome():
    return generate(make_input(
        building={"floors": 2, "parking": True, "parking_required": False},
        floors=[
            {"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "dining"},
                                   {"type": "bedroom", "count": 2}, {"type": "bathroom", "count": 2}]},
            {"level": 1, "rooms": [{"type": "family_lounge"},
                                   {"type": "bedroom", "count": 2, "attached_bathroom": True}]},
        ]))
