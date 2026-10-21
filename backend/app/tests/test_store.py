"""Plan store contract, run on SQLite always and on PostgreSQL when TEST_DATABASE_URL is set."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.core.config import BACKEND_DIR
from app.persistence.store import Store

from .conftest import PG_ADMIN_URL, fresh_database_url, settings

BACKENDS = ["sqlite", pytest.param("postgresql", marks=pytest.mark.skipif(
    not PG_ADMIN_URL, reason="set TEST_DATABASE_URL to a PostgreSQL server to test it"))]


@pytest.fixture(params=BACKENDS)
def target(request, tmp_path):
    if request.param == "sqlite":
        return str(tmp_path / "plans.db")
    return settings(database_url=fresh_database_url()).database_target


def test_backend_is_chosen_from_the_target(target):
    store = Store(target)
    try:
        assert store.backend == ("postgresql" if target.startswith("postgresql://") else "sqlite")
    finally:
        store.close()


def test_projects_jobs_and_plans_round_trip(target):
    store = Store(target)
    try:
        p = store.create_project("House", {"plot": {"width": 30}}, owner_id="u1")
        assert store.get_project(p["id"])["requirements"] == {"plot": {"width": 30}}
        store.update_project(p["id"], status="generated", summary={"options": 3})
        assert store.get_project(p["id"])["summary"] == {"options": 3}
        assert [x["id"] for x in store.list_projects("u1")] == [p["id"]]
        assert store.list_projects("someone-else") == []

        job = store.create_job(p["id"], {"a": 1}, "u1:key-1", owner_id="u1")
        assert job["state"] == "queued" and job["stages"] == []
        store.update_job(job["id"], state="completed", stages=[{"name": "x"}], result={"ok": True})
        assert store.job_by_idempotency("u1:key-1")["result"] == {"ok": True}
        assert store.latest_job_for_project(p["id"])["id"] == job["id"]

        assert store.save_plan_version("plan1", {"v": 1}, project_id=p["id"], job_id=job["id"], owner_id="u1") == 1
        assert store.save_plan_version("plan1", {"v": 2}, project_id=p["id"], job_id=None, note="edit", owner_id="u1") == 2
        assert store.get_plan("plan1")["candidate"] == {"v": 2}
        assert store.get_plan("plan1", 1)["candidate"] == {"v": 1}
        assert [v["version"] for v in store.plan_versions("plan1")] == [1, 2]

        assert store.delete_project(p["id"]) is True
        assert store.get_project(p["id"]) is None and store.get_plan("plan1") is None and store.get_job(job["id"]) is None
        assert store.delete_project(p["id"]) is False
    finally:
        store.close()


def test_duplicate_idempotency_key_is_rejected_and_rolled_back(target):
    store = Store(target)
    try:
        store.create_job(None, {}, "same-key")
        with pytest.raises(Exception):
            store.create_job(None, {}, "same-key")
        store.create_job(None, {}, "another-key")  # the store still works after the failed transaction
        assert store.job_by_idempotency("another-key") is not None
    finally:
        store.close()


def test_data_survives_reopening(target):
    store = Store(target)
    pid = store.create_project("Kept")["id"]
    store.close()
    again = Store(target)  # schema creation is idempotent
    try:
        assert again.get_project(pid)["name"] == "Kept"
        assert again.adopt_unowned("first-user") == 1
        assert again.list_projects("first-user")[0]["id"] == pid
    finally:
        again.close()


def test_concurrent_edits_get_distinct_versions(target):
    store = Store(target)
    try:
        with ThreadPoolExecutor(8) as ex:
            versions = list(ex.map(lambda i: store.save_plan_version("busy", {"i": i}, project_id=None, job_id=None),
                                   range(24)))
        assert sorted(versions) == list(range(1, 25))
    finally:
        store.close()


@pytest.mark.parametrize("url, expected", [
    ("postgresql://u:p@dpg-abc-a/floor_plans", "postgresql://u:p@dpg-abc-a/floor_plans"),
    ("postgres://u:p@host:5432/db", "postgres://u:p@host:5432/db"),
    ("  postgresql://u:p@host/db  ", "postgresql://u:p@host/db"),
    ("sqlite:///:memory:", ":memory:"),
    ("sqlite:///./floor_plans.db", str(BACKEND_DIR / "./floor_plans.db")),
])
def test_database_url_selects_the_backend(url, expected):
    assert settings(database_url=url).database_target == expected


def test_unsupported_database_url_is_refused():
    with pytest.raises(ValueError, match="sqlite:/// or postgresql://"):
        settings(database_url="mysql://u:p@host/db").database_target
