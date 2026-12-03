"""API-01, API-05, API-06, API-13, API-14: failures at the edges never become HTTP 500s or wrong job states."""
import asyncio
import time

import httpx
import pytest

from app.ai.extraction import guard_numbers
from app.ai.ollama import OllamaRequirementParser
from app.core.errors import AppError
from app.persistence.store import Store
from app.services.jobs import JobManager

from .conftest import make_input, settings


# ------------------------------------------------------------------------------------------------ API-06
@pytest.mark.parametrize("value", ["40ft", "forty", [40], {"v": 40}, True])
def test_guard_numbers_drops_values_that_are_not_numbers(value):
    notes: list[str] = []
    out = guard_numbers({"plot": {"width": value, "length": 40}}, "30 x 40 ft plot", notes)
    assert "width" not in out["plot"] and out["plot"]["length"] == 40
    assert any("not a number" in n for n in notes)


def test_guard_numbers_survives_a_plot_that_is_not_an_object():
    notes: list[str] = []
    assert "plot" not in guard_numbers({"plot": "30x40"}, "30x40", notes)


# ------------------------------------------------------------------------------------------------ API-05
def test_ollama_non_json_reply_is_an_invalid_answer_not_a_crash(monkeypatch):
    real = httpx.AsyncClient

    class Fake(real):
        def __init__(self, *a, **kw):
            kw["transport"] = httpx.MockTransport(lambda req: httpx.Response(200, text="<html>not json</html>"))
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", Fake)
    with pytest.raises(AppError) as e:
        asyncio.run(OllamaRequirementParser(settings()).parse_requirements("30x40 2bhk", {}))
    assert e.value.code == "LLM_OUTPUT_INVALID"


# ------------------------------------------------------------------------------------------------ API-01
def test_jobs_interrupted_by_a_restart_are_failed_and_retryable():
    store = Store(":memory:")
    running = store.create_job(None, {}, None)
    store.update_job(running["id"], state="generating_candidates")
    done = store.create_job(None, {}, None)
    store.update_job(done["id"], state="completed", result={"candidates": []})
    assert store.reconcile_interrupted_jobs() == 1
    j = store.get_job(running["id"])
    assert j["state"] == "failed" and j["error"]["code"] == "JOB_INTERRUPTED" and j["error"]["retryable"]
    assert store.get_job(done["id"])["state"] == "completed"


# ------------------------------------------------------------------------------------------------ API-13
def test_an_idempotency_race_returns_the_winners_job():
    store = Store(":memory:")
    jm = JobManager(store, settings())
    winner = store.create_job(None, make_input().model_dump(), "u:key-1")
    real = store.create_job
    calls = {"n": 0}

    def create_job(*a, **kw):  # the lookup missed it, then the insert hits the unique key
        calls["n"] += 1
        return real(*a, **kw)

    store.job_by_idempotency = lambda key, _real=store.job_by_idempotency: (  # type: ignore[method-assign]
        None if calls["n"] == 0 else _real(key))
    store.create_job = create_job  # type: ignore[method-assign]
    got = jm.submit(make_input(), None, "u:key-1")
    assert got["id"] == winner["id"]
    assert jm.stats()["running"] == 0 and jm._active == 0  # the slot taken for the loser was given back


# ------------------------------------------------------------------------------------------------ API-14
def test_a_failed_project_summary_never_fails_a_completed_job():
    store = Store(":memory:")
    project = store.create_project("p")

    def broken(*a, **kw):
        raise RuntimeError("summary write failed")

    store.update_project = broken  # type: ignore[method-assign]
    jm = JobManager(store, settings())
    job = jm.submit(make_input(), project["id"], None)
    t0 = time.time()
    while time.time() - t0 < 240:
        state = store.get_job(job["id"])["state"]
        if state in ("completed", "failed", "cancelled", "needs_clarification"):
            break
        time.sleep(0.3)
    assert store.get_job(job["id"])["state"] == "completed"
