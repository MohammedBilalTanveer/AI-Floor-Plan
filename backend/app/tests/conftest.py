from __future__ import annotations

import os
import uuid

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
        # vastu-common: the profile these tests were written for (the schema default became the anchor-first
        # vastu-planwright-priority in the Vastu generation upgrade; test_vastu_anchor_topologies covers it)
        "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-common"},
        "confirmed_assumptions": ["provisional_footprint"],
    }
    for k, v in over.items():
        base[k] = v
    return RequirementsInput.model_validate(base)


def settings(**kw) -> Settings:
    # tests never read the developer's .env (real keys, production values such as COOKIE_SECURE=true)
    base = {"database_url": "sqlite:///:memory:", "llm_provider": "rules", "generation_workers": 2, "openai_api_key": None,
            "auth_store": "memory", "jwt_secret": "test-secret-" + "x" * 40, "google_client_id": None,
            "ceiling_check": False}
    return Settings(_env_file=None, **{**base, **kw})


# Set TEST_DATABASE_URL to a PostgreSQL server URL (e.g. postgresql://postgres@localhost:5432/postgres) to run
# every app-level test against PostgreSQL; each app then gets its own throwaway database, dropped at the end.
PG_ADMIN_URL = os.environ.get("TEST_DATABASE_URL")
_created_dbs: list[str] = []


def fresh_database_url() -> str:
    if not PG_ADMIN_URL:
        return "sqlite:///:memory:"
    import psycopg

    name = f"planwright_test_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(PG_ADMIN_URL, autocommit=True) as conn:
        conn.execute(f"CREATE DATABASE {name}")
    _created_dbs.append(name)
    return PG_ADMIN_URL.rsplit("/", 1)[0] + "/" + name


def app_settings(**kw) -> Settings:
    """Settings for a full app: a fresh plan database (SQLite in memory, or PostgreSQL when configured)."""
    return settings(**{"database_url": fresh_database_url(), **kw})


@pytest.fixture(scope="session", autouse=True)
def _drop_test_databases():
    yield
    if _created_dbs:
        import psycopg

        with psycopg.connect(PG_ADMIN_URL, autocommit=True) as conn:
            for name in _created_dbs:
                conn.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def generate(inp: RequirementsInput, **kw):
    v = validate_requirements(inp)
    assert v.status == "ok", (v.questions, v.findings)
    return LayoutGenerator(v.normalized, settings(**kw)).run()


@pytest.fixture(scope="session")
def single_floor_outcome():
    return generate(make_input())


@pytest.fixture(scope="session")
def two_floor_outcome():
    # Pinned to vastu-common, the profile these selection tests were written for (the schema default became the
    # anchor-first vastu-planwright-priority in the Vastu generation upgrade; test_vastu_anchor_topologies covers it).
    return generate(make_input(
        preferences={"vastu_enabled": True, "vastu_profile": "vastu-common"},
        building={"floors": 2, "parking": True, "parking_required": False},
        floors=[
            {"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "dining"},
                                   {"type": "bedroom", "count": 2}, {"type": "bathroom", "count": 2}]},
            {"level": 1, "rooms": [{"type": "family_lounge"},
                                   {"type": "bedroom", "count": 2, "attached_bathroom": True}]},
        ]))
