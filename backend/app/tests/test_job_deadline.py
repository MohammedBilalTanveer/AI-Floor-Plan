"""P-1 / API-03: one job's searches share one time limit. A retry, a sized try or the whole plot's own search may give
itself a fresh budget, but never past the job's end (Settings.job_deadline_at)."""
import time

from app.planning.generator import LayoutGenerator
from app.services.requirements import validate_requirements
from app.tests.conftest import make_input, settings


def _norm():
    v = validate_requirements(make_input())
    assert v.normalized is not None
    return v.normalized


def test_a_fresh_budget_never_runs_past_the_jobs_end():
    end = time.monotonic() + 5.0
    gen = LayoutGenerator(_norm(), settings(generation_timeout_seconds=120.0, job_deadline_at=end))
    assert gen.deadline <= end
    gen.deadline = time.monotonic() + 1000.0  # what _run does after the sized tries
    # (the deadline is on the search's clock (planning/workclock.py): capped at the time left to the job's end, read
    # a few microseconds after ``end`` was)
    assert end - 1e-3 <= gen.deadline <= end


def test_without_a_job_end_the_budget_is_the_generators_own():
    gen = LayoutGenerator(_norm(), settings(generation_timeout_seconds=120.0))
    assert gen.deadline > time.monotonic() + 100.0


def test_child_searches_inherit_the_jobs_end():
    end = time.monotonic() + 5.0
    s = settings(job_deadline_at=end)
    child = s.model_copy(update={"generation_timeout_seconds": 60.0})  # as _retry and the alternatives build theirs
    assert child.job_deadline_at == end


def test_a_job_past_its_end_stops_promptly():
    t = time.monotonic()
    out = LayoutGenerator(_norm(), settings(job_deadline_at=t + 2.0, solver_time_limit_seconds=2.0)).run()
    assert time.monotonic() - t < 20.0
    assert out is not None
