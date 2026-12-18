"""Background generation jobs with real pipeline stages, cancellation and timeouts.

States: queued, validating_requirements, generating_candidates, validating_candidates,
scoring, rendering, completed, needs_clarification, failed, cancelled.
A job is never marked completed without at least one valid candidate, except an opt-in free-placement run, which
completes with no options and a plain-language message when the proposer finds nothing.
"""
from __future__ import annotations

import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger
from app.core.memory import collect, over_budget, rss_mb
from app.persistence.store import Store
from app.planning.ceiling import ceiling_note
from app.planning.generator import GenerationCancelled, GenerationOutcome, LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services import narrow_free
from app.services.alternatives import VASTU_ALT_BELOW, find_better_vastu, find_working
from app.services.requirements import validate_requirements
from app.services.serialize import candidate_summary

log = get_logger("jobs")

FREE_PLACE_MODE = "free_place"  # ``result["mode"]`` of a free-placement job
FREE_PLACE_FAMILY = "free-place"  # ``plan.generator.family`` of every plan such a job saves (the web app badges it)
FREE_PLACE_MAX_EXTRA_FLOORS = 2  # (free placement plans a ground floor and up to two floors above it)
NO_FREE_PLACE_MESSAGE = "No valid free-placement layout found for this brief."
FREE_PLACE_NOTE = ("Experimental: rooms were placed freely on a coarse grid, then sized and checked like every other plan. "
                   "The Vastu and score figures are the real graded numbers; they are not claimed to be better.")
STAGES = ["validating_requirements", "generating_candidates", "validating_candidates", "scoring", "rendering"]
TERMINAL = {"completed", "needs_clarification", "failed", "cancelled"}




def _past(settings: Settings) -> bool:
    """The job's time limit has passed (``Settings.job_deadline_at``)."""
    return bool(settings.job_deadline_at) and time.monotonic() > settings.job_deadline_at  # type: ignore[operator]


def stats_summary(stats: dict) -> dict:
    """The search counts for the job's log line. Every house type's statistics are not shaped alike (twin homes with
    different programs keep theirs under "twin"), and a log line must never fail a job whose plans are already saved."""
    floors = stats.get("floors")
    if isinstance(floors, dict):
        return {k: (v.get("valid_floor_layouts") if isinstance(v, dict) else v) for k, v in floors.items()}
    return {k: v for k, v in stats.items() if k in ("twin", "apartment")}


class JobManager:
    """Runs generation jobs on a bounded pool. Admission is limited three ways so the server degrades gracefully
    instead of exhausting its memory: at most ``max_concurrent_jobs`` run at once, at most ``max_queued_jobs`` wait
    behind them, and no job starts while resident memory is above ``memory_budget_mb`` (less the headroom a job needs).
    Every job releases what it held when it ends, whether it succeeded, failed or was cancelled."""

    def __init__(self, store: Store, settings: Settings) -> None:
        self.store = store
        self.s = settings
        self.slots = max(1, settings.max_concurrent_jobs)
        self.pool = ThreadPoolExecutor(max_workers=self.slots, thread_name_prefix="gen")
        self.cancel_flags: dict[str, threading.Event] = {}
        self._lock = threading.Lock()
        self._active = 0  # accepted and not finished: running + waiting
        self._running = 0
        self._free_jobs: dict[str, str] = {}  # owner -> the free-placement job they have waiting or running (one each)

    # ------------------------------------------------------------------ load
    def stats(self) -> dict:
        """What a monitor wants to know: jobs running and waiting, resident memory against its budget."""
        with self._lock:
            running, active = self._running, self._active
        return {"running": running, "queued": max(0, active - running), "slots": self.slots,
                "memory_mb": round(rss_mb()), "memory_budget_mb": self.s.memory_budget_mb or None}

    def _admit(self) -> None:
        """Take a place in the queue, or refuse the job in words the user can act on."""
        with self._lock:
            if self.s.max_queued_jobs > 0 and self._active >= self.slots + self.s.max_queued_jobs:
                raise AppError(ErrorCode.SERVER_BUSY, "Many plans are being generated right now.", 429,
                               suggestion="Please try again in a minute.")
            if self.s.memory_budget_mb > 0 and over_budget(self.s.memory_budget_mb, self.s.job_memory_headroom_mb):
                # what is resident may be the leftovers of finished jobs: give it back before turning anyone away
                collect()
                if over_budget(self.s.memory_budget_mb, self.s.job_memory_headroom_mb):
                    log.warning("memory budget reached: %.0f MB resident of %d MB", rss_mb(), self.s.memory_budget_mb)
                    raise AppError(ErrorCode.SERVER_BUSY, "The server is short of memory for another plan right now.", 429,
                                   suggestion="Please try again in a minute.")
            self._active += 1

    def _job_settings(self) -> Settings:
        """One solver thread per job when memory is getting tight (each thread builds its own models)."""
        budget = self.s.memory_budget_mb
        if budget > 0 and self.s.generation_workers > 1 and rss_mb() > 0.7 * budget:
            return self.s.model_copy(update={"generation_workers": 1})
        return self.s

    def submit(self, inp: RequirementsInput, project_id: str | None, idem: str | None,
               owner_id: str | None = None, free_place: bool = False) -> dict:
        if idem:
            existing = self.store.job_by_idempotency(idem)
            if existing:
                return existing
        owner = owner_id or "anonymous"
        if free_place:
            # one free-placement run per user at a time (it holds a solver for up to its whole time limit)
            with self._lock:
                if owner in self._free_jobs:
                    raise AppError(ErrorCode.RATE_LIMITED, "A free-placement run is already in progress for you.", 429,
                                   suggestion="Wait for it to finish (or cancel it), then try again.")
                self._free_jobs[owner] = ""  # (taken before the slot check, so two clicks cannot both pass)
        try:
            self._admit()
        except BaseException:
            self._release_free(owner, free_place)
            raise
        try:
            try:
                job = self.store.create_job(project_id, inp.model_dump(), idem, owner_id=owner_id)
            except Exception:
                existing = self.store.job_by_idempotency(idem) if idem else None
                if existing is None:
                    raise
                with self._lock:
                    self._active -= 1
                self._release_free(owner, free_place)
                return existing
            self.cancel_flags[job["id"]] = threading.Event()
            if free_place:
                with self._lock:
                    self._free_jobs[owner] = job["id"]
            self.pool.submit(self._run_guarded, job["id"], inp, project_id, owner_id, free_place)
        except BaseException:
            with self._lock:
                self._active -= 1
            self._release_free(owner, free_place)
            raise
        return job

    def _release_free(self, owner: str, free_place: bool) -> None:
        if free_place:
            with self._lock:
                self._free_jobs.pop(owner, None)

    def cancel(self, job_id: str) -> bool:
        ev = self.cancel_flags.get(job_id)
        job = self.store.get_job(job_id)
        if not job or job["state"] in TERMINAL or ev is None:
            return False
        ev.set()
        return True

    def _waiting(self) -> bool:
        with self._lock:
            return self._active > self._running

    def _ceiling_note(self, job_id: str, norm, shown, stages: list[dict], cancel: threading.Event) -> None:
        """After the plans are saved and shown: is the first option the best Vastu arrangement of the plot? A note on the
        job's result (planning/ceiling.py). Never delays anyone: it does not start while another job waits for a slot,
        stops when one arrives, and any failure only means no note."""
        if self._waiting():
            return
        try:
            note = ceiling_note(norm, self._job_settings(), shown, self.s.ceiling_time_limit_seconds,
                                lambda: cancel.is_set() or self._waiting())
            if note is None:
                return
            job = self.store.get_job(job_id) or {}
            self.store.update_job(job_id, state="completed", stages=stages,
                                  result={**(job.get("result") or {}), "vastu_ceiling": note})
        except GenerationCancelled:  # another job needs the slot: no note
            return
        except Exception:  # noqa: BLE001 - the plans are already there (and a finished job stays finished); the note is a bonus
            log.warning("job %s: vastu ceiling check failed: %s", job_id, traceback.format_exc())

    # ------------------------------------------------------------------ free placement (opt-in)
    def _run_free_place(self, job_id: str, inp: RequirementsInput, project_id: str | None,
                        owner_id: str | None = None) -> None:
        """The opt-in "free placement" run (planning/free_place.py): the same requirements, only the free-placement
        proposer for every floor (up to a ground floor and two above), a hard time limit (``free_place_time_limit_seconds``
        plus ``free_place_extra_floor_seconds`` for each floor above the ground), no alternatives search and
        no ceiling note. Plans pass the same validator as every plan. Finding nothing is a normal ending, not a failure:
        the job completes with no options and a plain-language message. The project's own best plan is never replaced."""
        cancel = self.cancel_flags[job_id]
        stages: list[dict] = []
        t0 = time.perf_counter()
        mark = {"mode": FREE_PLACE_MODE}
        if cancel.is_set():
            self.store.update_job(job_id, state="cancelled", stages=stages)
            self.cancel_flags.pop(job_id, None)
            return
        try:
            self.store.update_job(job_id, state="validating_requirements", stages=stages, result=mark)
            v = validate_requirements(inp)
            if v.status != "ok" or v.normalized is None:
                self.store.update_job(job_id, state="needs_clarification", stages=stages, result={
                    **mark, "validation": v.model_dump(mode="json")})
                return
            norm = v.normalized
            floors_above = max(0, sum(1 for f in norm.floors if f.level >= 0) - 1)
            settings = self._job_settings().model_copy(update={
                "generation_timeout_seconds": self.s.free_place_time_limit_seconds
                + self.s.free_place_extra_floor_seconds * min(floors_above, FREE_PLACE_MAX_EXTRA_FLOORS)})
            stages.append({"name": "generating_candidates", "status": "running", "info": {"free_placement": True}})
            self.store.update_job(job_id, state="generating_candidates", stages=stages, result=mark)
            gen = LayoutGenerator(norm, settings, cancel=cancel.is_set, free_place=True,
                                  progress=lambda stage, info: None)
            outcome = gen.run()
            narrow = None
            if not outcome.candidates and self.s.narrow_free_seconds > 0 and narrow_free.eligible(norm):
                # a narrow house of separate homes: the plain proposer finds nothing at standard sizes; the same proposer
                # with the narrow-plot relaxations (services/narrow_free.py), each told on the options
                narrow = self._narrow_free(norm, cancel, lambda stage, info: None)
                if narrow is not None:
                    outcome = GenerationOutcome(narrow.candidates, None, narrow.stats or outcome.stats, [])
            stages[-1].update(status="done", seconds=round(time.perf_counter() - t0, 3))
            seconds = round(time.perf_counter() - t0, 1)
            if not outcome.candidates:
                reason = (outcome.infeasibility or {}).get("message") or ""
                message = NO_FREE_PLACE_MESSAGE + (f" {reason}" if reason and not reason.startswith("No layout") else "")
                self.store.update_job(job_id, state="completed", stages=stages, result={
                    **mark, "candidates": [], "message": message, "stats": outcome.stats, "dropped_rooms": [],
                    "assumptions": [a.model_dump() for a in norm.assumptions],
                    "requirements_findings": [f.model_dump() for f in v.findings],
                    "free_place": {"seconds": seconds, "limit_seconds": settings.generation_timeout_seconds,
                                   "found": 0}})
                return
            stages.append({"name": "rendering", "status": "running", "info": {"candidates": len(outcome.candidates)}})
            self.store.update_job(job_id, state="rendering", stages=stages, result=mark)
            summaries = []
            for c in outcome.candidates:
                if cancel.is_set():
                    raise GenerationCancelled()
                # (every plan of this run was placed by the proposer, whatever family name the sizer gave its stilt floor)
                c.plan.generator = c.plan.generator.model_copy(update={"family": FREE_PLACE_FAMILY})
                version = self.store.save_plan_version(c.plan.id, c.model_dump(mode="json"), project_id=project_id,
                                                       job_id=job_id, note="generated (free placement)", owner_id=owner_id)
                summaries.append(candidate_summary(c, c.plan.id, version))
            stages[-1].update(status="done", seconds=round(time.perf_counter() - t0, 3))
            self.store.update_job(job_id, state="completed", stages=stages, result={
                **mark, "candidates": summaries, "stats": outcome.stats, "dropped_rooms": outcome.dropped_rooms,
                "assumptions": [a.model_dump() for a in norm.assumptions],
                "requirements_findings": [f.model_dump() for f in v.findings],
                "free_place": {"seconds": seconds, "limit_seconds": settings.generation_timeout_seconds,
                               "found": len(summaries), "note": narrow.note if narrow is not None else FREE_PLACE_NOTE},
                **({"narrow_free": {"note": narrow.note, "seconds": round(narrow.seconds, 1),
                                    "kitchen_closed": narrow.kitchen_closed}} if narrow is not None else {})})
            log.info("job %s (free placement) completed: %d candidates in %.1f s", job_id, len(summaries), seconds)
        except GenerationCancelled:
            self.store.update_job(job_id, state="cancelled", stages=stages)
        except Exception:  # noqa: BLE001 - never leak internals to the client
            log.error("job %s (free placement) failed: %s", job_id, traceback.format_exc())
            self.store.update_job(job_id, state="failed", stages=stages, error={
                "code": ErrorCode.INTERNAL_ERROR.value, "message": "Generation failed unexpectedly. Please retry."})
        finally:
            self.cancel_flags.pop(job_id, None)

    # ------------------------------------------------------------------ narrow houses, placed freely
    def _deadline_settings(self) -> Settings:
        """The job's settings with its end fixed now: every search it runs stops by ``job_time_limit_seconds`` from here."""
        s = self._job_settings()
        if self.s.job_time_limit_seconds <= 0:
            return s
        return s.model_copy(update={"job_deadline_at": time.monotonic() + self.s.job_time_limit_seconds})

    def _narrow_free(self, norm, cancel: threading.Event, enter, settings: Settings | None = None):
        """The narrow-plot fallback (services/narrow_free.py) for a brief nothing else planned: its result, or None (not
        eligible, nothing plans, or any error: the job then fails exactly as it did before)."""
        s = settings or self._job_settings()
        seconds = self.s.narrow_free_seconds
        if s.job_deadline_at:  # (within the job's own time limit)
            seconds = min(seconds, s.job_deadline_at - time.monotonic())
            if seconds <= 1.0:
                return None
        try:
            return narrow_free.run(norm, s, cancel.is_set, lambda stage, info: enter("generating_candidates", info),
                                   seconds=seconds)
        except GenerationCancelled:
            raise
        except Exception:  # noqa: BLE001 - the fallback is a bonus; the failure page stands without it
            log.warning("narrow free placement failed: %s", traceback.format_exc())
            return None

    def _narrow_threshold(self, norm, infeasibility: dict, cancel: threading.Event) -> None:
        """Where the failure page can say how wide the plot must be (see ``narrow_free.threshold_hint``)."""
        try:
            hint = narrow_free.threshold_hint(norm, self._job_settings(), cancel.is_set)
        except GenerationCancelled:
            raise
        except Exception:  # noqa: BLE001
            return
        if hint:
            infeasibility["message"] = f"{infeasibility.get('message', '')} {hint}".strip()
            infeasibility["width_hint"] = hint

    # ------------------------------------------------------------------ worker
    def _run_guarded(self, job_id: str, inp: RequirementsInput, project_id: str | None, owner_id: str | None,
                     free_place: bool = False) -> None:
        with self._lock:
            self._running += 1
        before = rss_mb()
        try:
            if free_place:
                self._run_free_place(job_id, inp, project_id, owner_id)
            else:
                self._run(job_id, inp, project_id, owner_id)
        finally:
            with self._lock:
                self._running -= 1
                self._active -= 1
            self._release_free(owner_id or "anonymous", free_place)
            collect()  # a big job leaves freed-but-resident memory behind; hand it back
            log.info("job %s released: %.0f MB resident (was %.0f at start)", job_id, rss_mb(), before)

    def _run(self, job_id: str, inp: RequirementsInput, project_id: str | None, owner_id: str | None = None) -> None:
        stages: list[dict] = []
        cancel = self.cancel_flags[job_id]
        if cancel.is_set():  # cancelled while it waited its turn
            self.store.update_job(job_id, state="cancelled", stages=stages)
            self.cancel_flags.pop(job_id, None)
            return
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
            job_s = self._deadline_settings()
            gen = LayoutGenerator(norm, job_s, cancel=cancel.is_set,
                                  progress=lambda stage, info: enter(stage, info))
            enter("generating_candidates")
            outcome = gen.run()
            narrow = None
            if not outcome.candidates and self.s.narrow_free_seconds > 0:
                # a narrow house of separate homes the usual search cannot plan: placed freely, every relaxation told
                # (only here, after the normal search and its retries failed, so no brief that plans today is touched)
                narrow = self._narrow_free(norm, cancel, enter, job_s)
                if narrow is not None:
                    outcome = GenerationOutcome(narrow.candidates, None, narrow.stats or outcome.stats, [])
                elif outcome.infeasibility is not None:
                    self._narrow_threshold(norm, outcome.infeasibility, cancel)
            if not outcome.candidates:
                alternatives: list[dict] = []
                if self.s.suggest_alternatives and not _past(job_s):
                    # try the changes most likely to make it fit, so the user can pick one that is known to work
                    alternatives = find_working(inp, job_s, cancel.is_set,
                                                progress=lambda title: enter("generating_candidates", {"checking_fix": title}))
                finish_stage()
                timed_out = _past(job_s)
                self.store.update_job(job_id, state="failed", stages=stages, error={
                    "code": (ErrorCode.GENERATION_TIMEOUT if timed_out else ErrorCode.NO_FEASIBLE_LAYOUT).value,
                    "message": (f"No layout was found within the {self.s.job_time_limit_seconds:g}-second limit."
                                if timed_out else "No layout satisfied every hard constraint."),
                    "infeasibility": outcome.infeasibility, "stats": outcome.stats, "alternatives": alternatives,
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
            if _past(job_s):  # the plans are the best found before the job's time limit
                outcome.stats = {**outcome.stats, "job_time_limit_reached": True}
            result = {"candidates": summaries, "stats": outcome.stats, "dropped_rooms": outcome.dropped_rooms,
                      "assumptions": [a.model_dump() for a in norm.assumptions],
                      "requirements_findings": [f.model_dump() for f in v.findings]}
            if narrow is not None:
                result["narrow_free"] = {"note": narrow.note, "seconds": round(narrow.seconds, 1),
                                         "kitchen_closed": narrow.kitchen_closed}
            best_v = outcome.candidates[0].vastu
            poor_vastu = (narrow is None and best_v.enabled and self.s.suggest_alternatives and best_v.score is not None
                          and (best_v.score < VASTU_ALT_BELOW or len(best_v.violations) >= 2))
            if poor_vastu:  # the plans are shown now; changes that would meet Vastu better are checked after
                result["vastu_alternatives_pending"] = True
            self.store.update_job(job_id, state="completed", stages=stages, result=result)
            if poor_vastu:
                try:
                    better = find_better_vastu(inp, self._deadline_settings(), best_v.score or 0.0, len(best_v.violations),
                                               cancel.is_set)
                except Exception:  # noqa: BLE001 - the plans are already there; the suggestions are a bonus
                    log.warning("job %s: vastu alternatives failed: %s", job_id, traceback.format_exc())
                    better = []
                result = {**result, "vastu_alternatives": better, "vastu_alternatives_pending": False}
                self.store.update_job(job_id, state="completed", stages=stages, result=result)
            if project_id:
                best = outcome.candidates[0]
                try:
                    self.store.update_project(project_id, status="generated", requirements=inp.model_dump(), summary={
                        "plot": f"{inp.plot.width:g} × {inp.plot.length:g} {inp.plot.unit}",
                        "facing": norm.facing, "floors": norm.apartment.storeys if norm.apartment else len(norm.floors),
                        "best_plan_id": best.plan.id,
                        "best_score": best.score.total, "candidates": len(outcome.candidates), "last_job_id": job_id})
                except Exception:  # noqa: BLE001 - the job is complete and its plans are saved; the summary is a nicety
                    log.warning("job %s: project summary update failed: %s", job_id, traceback.format_exc())
            log.info("job %s completed: %d candidates, stats=%s", job_id, len(summaries), stats_summary(outcome.stats))
            # (last: the project and the job are final by now)
            if self.s.ceiling_check and best_v.enabled and best_v.violations:
                self._ceiling_note(job_id, norm, outcome.candidates[0], stages, cancel)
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
