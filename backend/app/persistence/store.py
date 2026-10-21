"""SQLite persistence for projects, generation jobs and versioned plans.

The canonical plan model (not only the SVG) is stored for every version, with
requirements, generator/rule versions and validation results.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft',
  requirements_json TEXT,
  summary_json TEXT,
  owner_id TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  project_id TEXT,
  state TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  idempotency_key TEXT UNIQUE,
  requirements_json TEXT,
  stages_json TEXT,
  result_json TEXT,
  error_json TEXT,
  owner_id TEXT
);
CREATE TABLE IF NOT EXISTS plans (
  plan_id TEXT NOT NULL,
  version INTEGER NOT NULL,
  project_id TEXT,
  job_id TEXT,
  created_at TEXT NOT NULL,
  note TEXT,
  candidate_json TEXT NOT NULL,
  owner_id TEXT,
  PRIMARY KEY (plan_id, version)
);
CREATE INDEX IF NOT EXISTS idx_plans_project ON plans(project_id);
CREATE INDEX IF NOT EXISTS idx_jobs_project ON jobs(project_id);
"""
OWNER_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_projects_owner ON projects(owner_id);
CREATE INDEX IF NOT EXISTS idx_plans_owner ON plans(owner_id);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: str) -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA)
            for table in ("projects", "jobs", "plans"):  # databases created before accounts existed
                cols = {r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")}
                if "owner_id" not in cols:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN owner_id TEXT")
            self.conn.executescript(OWNER_INDEXES)
            self.conn.commit()

    def _exec(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self.lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur

    def _one(self, sql: str, args: tuple = ()) -> dict | None:
        with self.lock:
            row = self.conn.execute(sql, args).fetchone()
        return dict(row) if row else None

    def _all(self, sql: str, args: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    # ------------------------------------------------------------ projects
    def create_project(self, name: str, requirements: dict | None = None, owner_id: str | None = None) -> dict:
        pid = uuid.uuid4().hex
        ts = now()
        self._exec("INSERT INTO projects(id,name,created_at,updated_at,requirements_json,owner_id) VALUES (?,?,?,?,?,?)",
                   (pid, name, ts, ts, json.dumps(requirements) if requirements else None, owner_id))
        return self.get_project(pid)  # type: ignore[return-value]

    def get_project(self, pid: str) -> dict | None:
        row = self._one("SELECT * FROM projects WHERE id=?", (pid,))
        return _project(row) if row else None

    def list_projects(self, owner_id: str) -> list[dict]:
        return [_project(r) for r in self._all(
            "SELECT * FROM projects WHERE owner_id=? ORDER BY updated_at DESC LIMIT 200", (owner_id,))]

    def adopt_unowned(self, owner_id: str) -> int:
        """Give work created before accounts existed to the first account."""
        n = 0
        with self.lock:
            for table in ("projects", "jobs", "plans"):
                n += self.conn.execute(f"UPDATE {table} SET owner_id=? WHERE owner_id IS NULL", (owner_id,)).rowcount
            self.conn.commit()
        return n

    def update_project(self, pid: str, **fields: Any) -> dict | None:
        sets, args = [], []
        for k, v in fields.items():
            if k in ("requirements", "summary"):
                k = f"{k}_json"
                v = json.dumps(v) if v is not None else None
            sets.append(f"{k}=?")
            args.append(v)
        sets.append("updated_at=?")
        args.append(now())
        args.append(pid)
        self._exec(f"UPDATE projects SET {', '.join(sets)} WHERE id=?", tuple(args))
        return self.get_project(pid)

    def delete_project(self, pid: str) -> bool:
        with self.lock:
            cur = self.conn.execute("DELETE FROM projects WHERE id=?", (pid,))
            self.conn.execute("DELETE FROM plans WHERE project_id=?", (pid,))
            self.conn.execute("DELETE FROM jobs WHERE project_id=?", (pid,))
            self.conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------ jobs
    def create_job(self, project_id: str | None, requirements: dict, idem: str | None,
                   owner_id: str | None = None) -> dict:
        jid = uuid.uuid4().hex
        ts = now()
        self._exec("INSERT INTO jobs(id,project_id,state,created_at,updated_at,idempotency_key,requirements_json,"
                   "stages_json,owner_id) VALUES (?,?,?,?,?,?,?,?,?)",
                   (jid, project_id, "queued", ts, ts, idem, json.dumps(requirements), "[]", owner_id))
        return self.get_job(jid)  # type: ignore[return-value]

    def job_by_idempotency(self, key: str) -> dict | None:
        row = self._one("SELECT * FROM jobs WHERE idempotency_key=?", (key,))
        return _job(row) if row else None

    def get_job(self, jid: str) -> dict | None:
        row = self._one("SELECT * FROM jobs WHERE id=?", (jid,))
        return _job(row) if row else None

    def update_job(self, jid: str, *, state: str | None = None, stages: list | None = None,
                   result: dict | None = None, error: dict | None = None) -> None:
        sets, args = ["updated_at=?"], [now()]
        if state is not None:
            sets.append("state=?")
            args.append(state)
        if stages is not None:
            sets.append("stages_json=?")
            args.append(json.dumps(stages))
        if result is not None:
            sets.append("result_json=?")
            args.append(json.dumps(result))
        if error is not None:
            sets.append("error_json=?")
            args.append(json.dumps(error))
        args.append(jid)
        self._exec(f"UPDATE jobs SET {', '.join(sets)} WHERE id=?", tuple(args))

    def latest_job_for_project(self, pid: str) -> dict | None:
        row = self._one("SELECT * FROM jobs WHERE project_id=? ORDER BY created_at DESC LIMIT 1", (pid,))
        return _job(row) if row else None

    # ------------------------------------------------------------ plans
    def save_plan_version(self, plan_id: str, candidate: dict, *, project_id: str | None, job_id: str | None,
                          note: str | None = None, owner_id: str | None = None) -> int:
        with self.lock:
            row = self.conn.execute("SELECT MAX(version) AS v FROM plans WHERE plan_id=?", (plan_id,)).fetchone()
            version = (row["v"] or 0) + 1
            self.conn.execute("INSERT INTO plans(plan_id,version,project_id,job_id,created_at,note,candidate_json,owner_id)"
                              " VALUES (?,?,?,?,?,?,?,?)",
                              (plan_id, version, project_id, job_id, now(), note, json.dumps(candidate), owner_id))
            self.conn.commit()
        return version

    def get_plan(self, plan_id: str, version: int | None = None) -> dict | None:
        if version is None:
            row = self._one("SELECT * FROM plans WHERE plan_id=? ORDER BY version DESC LIMIT 1", (plan_id,))
        else:
            row = self._one("SELECT * FROM plans WHERE plan_id=? AND version=?", (plan_id, version))
        if not row:
            return None
        return {"plan_id": row["plan_id"], "version": row["version"], "project_id": row["project_id"],
                "job_id": row["job_id"], "created_at": row["created_at"], "note": row["note"],
                "owner_id": row["owner_id"], "candidate": json.loads(row["candidate_json"])}

    def plan_versions(self, plan_id: str) -> list[dict]:
        return self._all("SELECT version, created_at, note FROM plans WHERE plan_id=? ORDER BY version", (plan_id,))


def _project(r: dict) -> dict:
    return {"id": r["id"], "name": r["name"], "created_at": r["created_at"], "updated_at": r["updated_at"],
            "status": r["status"], "requirements": json.loads(r["requirements_json"]) if r["requirements_json"] else None,
            "summary": json.loads(r["summary_json"]) if r["summary_json"] else None, "owner_id": r["owner_id"]}


def _job(r: dict) -> dict:
    return {"id": r["id"], "project_id": r["project_id"], "state": r["state"], "created_at": r["created_at"],
            "updated_at": r["updated_at"], "stages": json.loads(r["stages_json"] or "[]"),
            "result": json.loads(r["result_json"]) if r["result_json"] else None,
            "error": json.loads(r["error_json"]) if r["error_json"] else None,
            "requirements": json.loads(r["requirements_json"]) if r["requirements_json"] else None,
            "owner_id": r["owner_id"]}
