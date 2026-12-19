"""API / persistence / job slice of the full-coverage campaign (Phase 16 H and Phase 20), in-process.

The FastAPI app runs inside this process (TestClient) on a throwaway SQLite file, in-memory accounts and the offline
rules provider: no network, no deployed service. One brief per house type goes through the real job runner
(submit -> poll -> plans -> per-floor SVG -> PDF / DXF / JSON / report), then the job and API contracts are checked:
idempotency, cancellation, ownership, rate limits, error shapes, project save / reload / versions, and the AI-guided
Vastu flow (recommend -> accept -> compare -> reject -> feedback).

    python -m scripts.coverage_api [--out docs/full-test-campaign/raw/api_results.jsonl]
"""
from __future__ import annotations

import re
import argparse
import json
import os
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]



TOKEN = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]*)?")


def redact(text: str) -> str:
    """Never record an access or refresh token (a signed JWT) in the campaign's evidence."""
    return TOKEN.sub("<redacted token>", text)

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs" / "full-test-campaign" / "raw" / "api_results.jsonl"))
    a = ap.parse_args()
    out_path = Path(a.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("")
    import logging

    logging.disable(logging.WARNING)
    from fastapi.testclient import TestClient

    from app.core.config import Settings
    from app.main import create_app
    from scripts.coverage_scenarios.base import make_case

    db = Path(tempfile.mkdtemp()) / "campaign_api.db"
    s = Settings(_env_file=None, database_url=f"sqlite:///{db}", llm_provider="rules", generation_workers=1,
                 openai_api_key=None, auth_store="memory", jwt_secret="campaign-" + "x" * 40, google_client_id=None,
                 ceiling_check=False, rate_limit_per_minute=1000, auth_rate_limit_per_minute=1000)
    results: list[dict] = []

    def rec(name: str, ok: bool, detail: str = "", seconds: float | None = None, **extra) -> None:
        results.append({"check": name, "ok": bool(ok), "detail": redact(str(detail))[:400], "seconds": seconds, **extra})
        with open(out_path, "a", encoding="utf-8") as fh:  # as it goes: the app's shutdown with jobs still queued
            fh.write(json.dumps(results[-1]) + "\n")       # has crashed the interpreter (segfault) after the last check
        print(("PASS " if ok else "FAIL ") + name + (f" | {detail}" if detail and not ok else ""), flush=True)

    with TestClient(create_app(s)) as c:
        r = c.post("/api/v1/auth/signup", json={"name": "Campaign", "email": "campaign@example.com", "password": "Plan2026x"})
        rec("auth.signup", r.status_code == 201, r.text[:200])
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        rec("health", c.get("/api/v1/health").json().get("status") == "ok")
        cap = c.get("/api/v1/capabilities").json()
        rec("capabilities.rules_provider", cap.get("llm", {}).get("provider") == "rules", str(cap.get("llm")))

        def wait(job_id: str, limit: float = 420.0) -> dict:
            t0 = time.time()
            while time.time() - t0 < limit:
                job = c.get(f"/api/v1/jobs/{job_id}").json()
                if job["state"] in ("completed", "failed", "needs_clarification", "cancelled"):
                    return job
                time.sleep(0.5)
            return {"state": "TIMEOUT"}

        briefs = [
            ("independent G", make_case("API", "X", 30, 40, "independent", ["2BHK"], vastu="VB")),
            ("independent G+2 lift parking", make_case("API", "X", 40, 60, "independent", ["3BHK", "U-LOUNGE2", "U-1BED"],
                                                      lift=True, parking=True, vastu="VB")),
            ("duplex", make_case("API", "X", 30, 50, "duplex", ["2BHK", "U-LOUNGE2"], vastu="VB", facing="north")),
            ("triplex", make_case("API", "X", 40, 60, "triplex", ["3BHK", "U-LOUNGE2", "U-1BED"], vastu="VB")),
            ("stilt G+2 lift", make_case("API", "X", 30, 40, "stilt", ["STILT-STORE", "2BHK", "U-LOUNGE2"], lift=True,
                                         parking=True, vastu="VB")),
            ("flats per floor", make_case("API", "X", 40, 60, "flats_per_floor", ["2BHK", "1BHK", "3BHK"], vastu="VB")),
            ("twin different homes", make_case("API", "X", 50, 60, "twin", ["2BHK"], vastu="VB", twin_units=[
                {"id": "a", "floors": [{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"},
                                                              {"type": "bedroom", "count": 2}, {"type": "bathroom"}]}]},
                {"id": "b", "floors": [{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"},
                                                              {"type": "bedroom"}, {"type": "bathroom"}]}]}])),
            ("apartment G+3 4 flats", make_case("API", "X", 60, 60, "apartment", ["2BHK"], storeys=4, units_per_floor=4,
                                                lift=None, parking=None, vastu="VB")),
            ("basement parking", make_case("API", "X", 40, 60, "independent", ["2BHK", "U-LOUNGE2"], lift=True,
                                           parking=True, basement={"level": "below", "use": "parking"}, vastu="VB")),
            ("infeasible", make_case("API", "X", 20, 20, "independent", ["3BHK+PSS"], vastu="VB")),
            ("clarification", make_case("API", "X", 30, 40, "independent", ["2BHK", ""], vastu="VB")),
        ]
        first_job, first_plan = None, None
        for name, case in briefs:
            t0 = time.time()
            proj = c.post("/api/v1/projects", json={"name": f"Campaign {name}"}).json()
            r = c.post("/api/v1/plans/generate", json={"project_id": proj["id"], "requirements": case["input"]})
            if r.status_code != 202:
                rec(f"job.{name}.submit", False, f"{r.status_code} {r.text[:200]}")
                continue
            job = wait(r.json()["job_id"])
            secs = round(time.time() - t0, 1)
            state = job["state"]
            want = {"infeasible": "failed", "clarification": "needs_clarification"}.get(name, "completed")
            rec(f"job.{name}.state", state == want, f"state {state} want {want}; {str(job.get('error'))[:200]}", secs)
            if state == "failed":
                inf = (job.get("result") or {}).get("infeasibility") or {}
                rec(f"job.{name}.explained", bool(inf.get("suggestions") or inf.get("explained")
                                                  or (job.get("error") or {}).get("message")), str(job.get("error"))[:200])
            if state != "completed":
                continue
            cands = job["result"]["candidates"]
            rec(f"job.{name}.candidates_valid", bool(cands) and all(x["valid"] for x in cands), f"{len(cands)} candidates")
            pid = cands[0]["plan_id"]
            if first_job is None:
                first_job, first_plan = job, pid
                first_job_id = r.json()["job_id"]
            plan = c.get(f"/api/v1/plans/{pid}").json()
            levels = [f["level"] for f in plan["candidate"]["plan"]["floors"]]
            svgs = [c.get(f"/api/v1/plans/{pid}/svg?level={lv}") for lv in levels]
            rec(f"export.{name}.svg_every_floor", all(x.status_code == 200 and x.text.lstrip().startswith("<svg") for x in svgs),
                f"levels {levels}")
            for fmt, head in (("pdf", b"%PDF"), ("dxf", b"  0"), ("json", b"{"), ("svg", b"<")):
                x = c.get(f"/api/v1/plans/{pid}/exports/{fmt}")
                ok = x.status_code == 200 and x.content.lstrip()[:len(head.strip())] == head.strip()
                if fmt == "json" and ok:
                    body = x.json()
                    got = body.get("plan", body).get("floors") if isinstance(body, dict) else None
                    ok = got is not None and [f["level"] for f in got] == levels
                rec(f"export.{name}.{fmt}", ok, f"{x.status_code} {x.headers.get('content-type')}")
            rep = c.get(f"/api/v1/plans/{pid}/report")
            rec(f"export.{name}.report", rep.status_code == 200 and rep.json()["validation"]["valid"])
            got = c.get(f"/api/v1/projects/{proj['id']}").json()
            rec(f"persist.{name}.project_reload", got.get("id") == proj["id"], str(list(got)[:6]))

        # ---- idempotency
        case = make_case("API", "X", 30, 40, "independent", ["1BHK"], vastu="V0")
        r1 = c.post("/api/v1/plans/generate", json={"requirements": case["input"]}, headers={"Idempotency-Key": "camp-1"})
        r2 = c.post("/api/v1/plans/generate", json={"requirements": case["input"]}, headers={"Idempotency-Key": "camp-1"})
        rec("job.idempotency", r1.json().get("job_id") == r2.json().get("job_id"), f"{r1.json()} {r2.json()}")
        wait(r1.json()["job_id"])
        # ---- cancellation of a long job
        big = make_case("API", "X", 40, 60, "independent", ["3BHK+PSS", "U-LOUNGE2", "U-STUDY", "U-1BED"], lift=True,
                        parking=True, vastu="VH")
        j = c.post("/api/v1/plans/generate", json={"requirements": big["input"]}).json()
        time.sleep(1.0)
        cr = c.post(f"/api/v1/jobs/{j['job_id']}/cancel")
        end = wait(j["job_id"], 120)
        rec("job.cancel", cr.status_code in (200, 202) and end["state"] in ("cancelled", "completed"),
            f"cancel {cr.status_code}, final {end['state']}")
        # ---- edits and versions on the first plan
        if first_plan:
            plan = c.get(f"/api/v1/plans/{first_plan}").json()
            room = plan["candidate"]["plan"]["floors"][0]["rooms"][0]
            e = c.post(f"/api/v1/plans/{first_plan}/edits", json={"base_version": plan["version"], "command": {
                "type": "rename_room", "level": plan["candidate"]["plan"]["floors"][0]["level"], "room_id": room["id"],
                "name": "Campaign Hall"}})
            rec("persist.edit_new_version", e.status_code == 200 and e.json().get("version") == plan["version"] + 1,
                e.text[:200])
            v1 = c.get(f"/api/v1/plans/{first_plan}?version={plan['version']}")
            rec("persist.version_retrieval", v1.status_code == 200 and v1.json().get("version") == plan["version"])
            stale = c.post(f"/api/v1/plans/{first_plan}/edits", json={"base_version": plan["version"], "expect_latest": True, "command": {
                "type": "rename_room", "level": plan["candidate"]["plan"]["floors"][0]["level"], "room_id": room["id"],
                "name": "Stale"}})
            rec("persist.stale_edit_conflict", stale.status_code == 409, f"{stale.status_code}")
        # ---- errors
        r = c.get("/api/v1/plans/does-not-exist")
        rec("api.not_found", r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND")
        r = c.post("/api/v1/requirements/validate", json={"plot": {"width": -3}})
        rec("api.invalid_input_422", r.status_code == 422 and "Traceback" not in r.text)
        r = c.post("/api/v1/plans/generate", json={"requirements": {"plot": {"width": "abc"}}})
        rec("api.generate_bad_body", r.status_code == 422, f"{r.status_code}")
        # ---- ownership
        o = c.post("/api/v1/auth/signup", json={"name": "Other", "email": "other@example.com", "password": "Plan2026x"})
        h = {"Authorization": f"Bearer {o.json()['access_token']}"}
        if first_plan and first_job:
            rec("auth.ownership_plan", c.get(f"/api/v1/plans/{first_plan}", headers=h).status_code in (403, 404))
            rec("auth.ownership_job", c.get(f"/api/v1/jobs/{first_job_id}", headers=h).status_code in (403, 404))
        rec("auth.anonymous_rejected", c.get("/api/v1/projects", headers={"Authorization": ""}).status_code in (401, 403))
        # ---- AI-guided Vastu (offline rules provider)
        if first_job:
            r = c.post(f"/api/v1/jobs/{first_job_id}/vastu-recommendations", json={"provider": "auto"})
            rec("ai_vastu.recommend", r.status_code == 201, r.text[:200])
            if r.status_code == 201:
                rec_ = r.json()
                rec("ai_vastu.provider_offline", "rules" in json.dumps(rec_).lower() or "deterministic" in json.dumps(rec_).lower(),
                    str(rec_.get("provider")))
                g = c.post(f"/api/v1/jobs/{first_job_id}/ai-vastu-guided", json={"recommendation_id": rec_["id"]})
                rec("ai_vastu.accept_guided_job", g.status_code == 202, g.text[:200])
                if g.status_code == 202:
                    gj = wait(g.json()["job_id"])
                    rec("ai_vastu.guided_job_done", gj["state"] in ("completed", "failed"), gj["state"])
                got = c.get(f"/api/v1/vastu-recommendations/{rec_['id']}").json()
                rec("ai_vastu.compare_record", "status" in got, str(got.get("status")))
                fb = c.post(f"/api/v1/vastu-recommendations/{rec_['id']}/feedback", json={"rating": 4, "comment": "campaign"})
                rec("ai_vastu.feedback", fb.status_code == 200, fb.text[:200])
                r2 = c.post(f"/api/v1/jobs/{first_job_id}/vastu-recommendations", json={}).json()
                rj = c.post(f"/api/v1/vastu-recommendations/{r2['id']}/reject").json()
                rec("ai_vastu.reject", rj.get("status") == "rejected", str(rj)[:200])
                after = c.post(f"/api/v1/jobs/{first_job_id}/ai-vastu-guided", json={"recommendation_id": r2["id"]})
                rec("ai_vastu.rejected_not_runnable", after.status_code == 409, f"{after.status_code}")

    # ---- rate limit (a fresh app with a limit of 2 generations per minute)
    s2 = s.model_copy(update={"rate_limit_per_minute": 2, "database_url": f"sqlite:///{db}.rl"})
    with TestClient(create_app(s2)) as c:
        r = c.post("/api/v1/auth/signup", json={"name": "Rl", "email": "rl@example.com", "password": "Plan2026x"})
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        case = make_case("API", "X", 30, 40, "independent", ["1BHK"], vastu="V0")
        codes = [c.post("/api/v1/plans/generate", json={"requirements": case["input"]}).status_code for _ in range(4)]
        rec("api.rate_limit", 429 in codes, f"codes {codes}")
    print(f"{sum(r['ok'] for r in results)}/{len(results)} API checks passed -> {out_path}", flush=True)
    os._exit(0)  # skip interpreter teardown with the in-process job threads still alive


if __name__ == "__main__":
    main()
