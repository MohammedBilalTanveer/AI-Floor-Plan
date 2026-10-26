"""Background generation jobs with real pipeline stages, cancellation and timeouts.

States: queued, validating_requirements, generating_candidates, validating_candidates,
scoring, rendering, completed, needs_clarification, failed, cancelled.
A job is never marked completed without at least one valid candidate.
"""
from __future__ import annotations

import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from app.core.config import Settings
from app.core.errors import ErrorCode
from app.core.logging import get_logger
from app.persistence.store import Store
from app.planning.generator import GenerationCancelled, LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.services.serialize import candidate_summary

log = get_logger("jobs")

STAGES = ["validating_requirements", "generating_candidates", "validating_candidates", "scoring", "rendering"]
TERMINAL = {"completed", "needs_clarification", "failed", "cancelled"}


class JobManager:
    def __init__(self, store: Store, settings: Settings) -> None:
        self.store = store
        self.s = settings
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="gen")
        self.cancel_flags: dict[str, threading.Event] = {}

    def submit(self, inp: RequirementsInput, project_id: str | None, idem: str | None,
               owner_id: str | None = None) -> dict:
        if idem:
            existing = self.store.job_by_idempotency(idem)
            if existing:
                return existing
        job = self.store.create_job(project_id, inp.model_dump(), idem, owner_id=owner_id)
        self.cancel_flags[job["id"]] = threading.Event()
        self.pool.submit(self._run, job["id"], inp, project_id, owner_id)
        return job

    def cancel(self, job_id: str) -> bool:
        ev = self.cancel_flags.get(job_id)
        job = self.store.get_job(job_id)
        if not job or job["state"] in TERMINAL or ev is None:
            return False
        ev.set()
        return True

    # ------------------------------------------------------------------ worker
    def _run(self, job_id: str, inp: RequirementsInput, project_id: str | None, owner_id: str | None = None) -> None:
        stages: list[dict] = []
        cancel = self.cancel_flags[job_id]
        current = {"name": None, "t0": 0.0}

        def enter(name: str, info: dict | None = None) -> None:
            if current["name"] == name:
                if info:
                    stages[-1].setdefault("info", {}).update(info)
                    self.store.update_job(job_id, stages=stages)
                return
            t = time.perf_counter()
            if stages and stages[-1].get("status") == "running":
                stages[-1]["status"] = "done"
                stages[-1]["seconds"] = round(t - current["t0"], 3)
            current["name"], current["t0"] = name, t
            stages.append({"name": name, "status": "running", "info": info or {}})
            self.store.update_job(job_id, state=name, stages=stages)

        def finish_stage() -> None:
            if stages and stages[-1]["status"] == "running":
                stages[-1]["status"] = "done"
                stages[-1]["seconds"] = round(time.perf_counter() - current["t0"], 3)

        try:
            enter("validating_requirements")
            v = validate_requirements(inp)
            if v.status != "ok" or v.normalized is None:
                finish_stage()
                self.store.update_job(job_id, state="needs_clarification", stages=stages, result={
                    "validation": v.model_dump(mode="json")})
                return
            norm = v.normalized
            gen = LayoutGenerator(norm, self.s, cancel=cancel.is_set,
                                  progress=lambda stage, info: enter(stage, info))
            enter("generating_candidates")
            outcome = gen.run()
            if not outcome.candidates:
                finish_stage()
                self.store.update_job(job_id, state="failed", stages=stages, error={
                    "code": ErrorCode.NO_FEASIBLE_LAYOUT.value,
                    "message": "No layout satisfied every hard constraint.",
                    "infeasibility": outcome.infeasibility, "stats": outcome.stats,
                })
                return
            enter("rendering", {"candidates": len(outcome.candidates)})
            summaries = []
            for c in outcome.candidates:
                if cancel.is_set():
                    raise GenerationCancelled()
                version = self.store.save_plan_version(c.plan.id, c.model_dump(mode="json"), project_id=project_id,
                                                       job_id=job_id, note="generated", owner_id=owner_id)
                summaries.append(candidate_summary(c, c.plan.id, version))
            finish_stage()
            result = {"candidates": summaries, "stats": outcome.stats, "dropped_rooms": outcome.dropped_rooms,
                      "assumptions": [a.model_dump() for a in norm.assumptions],
                      "requirements_findings": [f.model_dump() for f in v.findings]}
            self.store.update_job(job_id, state="completed", stages=stages, result=result)
            if project_id:
                best = outcome.candidates[0]
                self.store.update_project(project_id, status="generated", requirements=inp.model_dump(), summary={
                    "plot": f"{inp.plot.width:g} × {inp.plot.length:g} {inp.plot.unit}",
                    "facing": norm.facing, "floors": norm.apartment.storeys if norm.apartment else len(norm.floors),
                    "best_plan_id": best.plan.id,
                    "best_score": best.score.total, "candidates": len(outcome.candidates), "last_job_id": job_id})
            log.info("job %s completed: %d candidates, stats=%s", job_id, len(summaries),
                     {k: v_["valid_floor_layouts"] for k, v_ in outcome.stats["floors"].items()})
        except GenerationCancelled:
            finish_stage()
            self.store.update_job(job_id, state="cancelled", stages=stages)
        except Exception:  # noqa: BLE001 - never leak internals to the client
            log.error("job %s failed: %s", job_id, traceback.format_exc())
            finish_stage()
            self.store.update_job(job_id, state="failed", stages=stages, error={
                "code": ErrorCode.INTERNAL_ERROR.value, "message": "Generation failed unexpectedly. Please retry."})
        finally:
            self.cancel_flags.pop(job_id, None)
