"""HTTP API (/api/v1). Contracts are documented through OpenAPI at /docs."""
from __future__ import annotations

import copy
import json


from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, Field

from app.auth.routes import current_user
from app.auth.service import UserPublic
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.domain.catalog import CATALOG, USER_ROOM_TYPES
from app.domain.findings import Candidate
from app.design.schema import DesignPut
from app.domain.house_types import FEATURES_COMING, HOUSE_TYPES
from app.drawing.dxf import render_dxf
from app.drawing.pdf import PAGES, render_pdf
from app.drawing.primitives import DrawOptions
from app.drawing.svg import render_building_svg, render_floor_svg
from app.persistence.store import Store
from app.rules.vastu import available_profiles, load_profile
from app.schemas.requirements import RequirementsInput, RequirementsValidation
from app.schemas.layout_strategy import LayoutStrategy
from app.services import vastu_recommendations as VR
from app.services.edits import EditRequest, apply_edit
from app.services.jobs import JobManager
from app.services.parsing import ParseRequest, ParseResponse, provider_ready, make_parser, parse_prompt
from app.services.requirements import MAX_FLOORS_SUPPORTED, validate_requirements
from app.services.serialize import candidate_summary
from app.validation.validator import validate_plan

from .deps import get_jobs, get_settings_dep, get_store, rate_limit

router = APIRouter()


def _own(row: dict | None, user: UserPublic) -> dict | None:
    """Rows of other users are indistinguishable from missing rows (no existence leak)."""
    return row if row is not None and row.get("owner_id") == user.id else None


def _public(row: dict) -> dict:
    return {k: v for k, v in row.items() if k != "owner_id"}


APP_VERSION = "0.1.0"


# ---------------------------------------------------------------- system
@router.get("/health", tags=["system"])
def health(request: Request) -> dict:
    jobs = getattr(request.app.state, "jobs", None)
    return {"status": "ok", "version": APP_VERSION, **({"load": jobs.stats()} if jobs is not None else {})}


@router.get("/capabilities", tags=["system"])
async def capabilities(settings: Settings = Depends(get_settings_dep)) -> dict:
    providers = []
    for name in settings.llm_chain:
        ready = await provider_ready(name, make_parser(name, settings)) is None
        providers.append({"name": name, "available": ready, "external": name == "openai",
                          "model": settings.openai_model if name == "openai" else settings.ollama_model})
    active = next((p for p in providers if p["available"]), None)
    return {
        "version": APP_VERSION,
        "llm": {"provider": active["name"] if active else "rules", "available": active is not None,
                "model": active["model"] if active else None, "chain": providers, "fallback": "rules"},
        "plot_shapes": ["rectangle"],
        "house_types": [{"type": k, "label": v.label, "summary": v.summary, "available": v.available}
                        for k, v in HOUSE_TYPES.items()],
        "units": ["ft", "m"],
        "max_floors": MAX_FLOORS_SUPPORTED,
        "room_types": [{"type": t, "label": CATALOG[t].label, "min_area_m2": CATALOG[t].min_area_m2,
                        "target_area_m2": CATALOG[t].target_area_m2, "min_width_mm": CATALOG[t].min_short_mm}
                       for t in USER_ROOM_TYPES],
        "export_formats": [
            {"format": "svg", "label": "SVG drawing", "status": "stable"},
            {"format": "pdf", "label": "PDF sheet + report", "status": "stable", "pages": list(PAGES)},
            {"format": "dxf", "label": "DXF (CAD)", "status": "beta",
             "note": "Audited with ezdxf; verify in your CAD software before relying on it."},
            {"format": "json", "label": "Canonical plan JSON", "status": "stable"},
        ],
        "vastu_profiles": available_profiles(),
        "auth": {"providers": ["password"] + (["google"] if settings.google_client_id else []),
                 "google_client_id": settings.google_client_id, "otp": False},
        "features": {"editing": ["rename_room", "swap_rooms", "move_wall"], "multi_floor": True,
                     "jurisdiction_rules": False, "lift": True, "ai_vastu_guided": True,
                     **{k: False for k in FEATURES_COMING}},
        "vastu_default_profile": "vastu-planwright-priority",
    }


@router.get("/vastu/profiles/{profile_id}", tags=["rules"])
def vastu_profile(profile_id: str) -> dict:
    try:
        # a copy: the profile is cached for the whole process and the planner reads it, so no caller may change it
        return copy.deepcopy(load_profile(profile_id))
    except KeyError:
        raise AppError(ErrorCode.NOT_FOUND, "Unknown Vastu profile.", 404)


# ---------------------------------------------------------------- requirements
@router.post("/requirements/parse", response_model=ParseResponse, tags=["requirements"],
             dependencies=[Depends(rate_limit)])
async def requirements_parse(req: ParseRequest, settings: Settings = Depends(get_settings_dep),
                             user: UserPublic = Depends(current_user)) -> ParseResponse:
    return await parse_prompt(req, settings)


@router.post("/requirements/validate", response_model=RequirementsValidation, tags=["requirements"])
def requirements_validate(inp: RequirementsInput, user: UserPublic = Depends(current_user)) -> RequirementsValidation:
    return validate_requirements(inp)


# ---------------------------------------------------------------- projects
class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    requirements: RequirementsInput | None = None


class ProjectPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=80)
    requirements: RequirementsInput | None = None


@router.get("/projects", tags=["projects"])
def list_projects(store: Store = Depends(get_store), user: UserPublic = Depends(current_user)) -> list[dict]:
    return [_public(p) for p in store.list_projects(user.id)]


@router.post("/projects", tags=["projects"], status_code=201)
def create_project(body: ProjectCreate, store: Store = Depends(get_store), user: UserPublic = Depends(current_user)) -> dict:
    return _public(store.create_project(body.name, body.requirements.model_dump() if body.requirements else None,
                                        owner_id=user.id))


@router.get("/projects/{project_id}", tags=["projects"])
def get_project(project_id: str, store: Store = Depends(get_store), user: UserPublic = Depends(current_user)) -> dict:
    p = _own(store.get_project(project_id), user)
    if not p:
        raise AppError(ErrorCode.NOT_FOUND, "Project not found.", 404)
    p["latest_job"] = store.latest_job_for_project(project_id)
    if p["latest_job"]:
        p["latest_job"].pop("requirements", None)
        p["latest_job"] = _public(p["latest_job"])
    return _public(p)


@router.patch("/projects/{project_id}", tags=["projects"])
def patch_project(project_id: str, body: ProjectPatch, store: Store = Depends(get_store), user: UserPublic = Depends(current_user)) -> dict:
    if not _own(store.get_project(project_id), user):
        raise AppError(ErrorCode.NOT_FOUND, "Project not found.", 404)
    fields: dict = {}
    if body.name is not None:
        fields["name"] = body.name
    if body.requirements is not None:
        fields["requirements"] = body.requirements.model_dump()
    return _public(store.update_project(project_id, **fields))  # type: ignore[arg-type]


@router.delete("/projects/{project_id}", tags=["projects"], status_code=204)
def delete_project(project_id: str, store: Store = Depends(get_store), user: UserPublic = Depends(current_user)) -> Response:
    if not _own(store.get_project(project_id), user) or not store.delete_project(project_id):
        raise AppError(ErrorCode.NOT_FOUND, "Project not found.", 404)
    return Response(status_code=204)


# ---------------------------------------------------------------- generation
class GenerateRequest(BaseModel):
    project_id: str | None = None
    requirements: RequirementsInput
    # opt-in "free placement" run: only the coarse free-placement proposer plans the ground floor (experimental, labelled)
    free_place: bool = False


@router.post("/plans/generate", tags=["plans"], status_code=202, dependencies=[Depends(rate_limit)])
def generate(body: GenerateRequest, idempotency_key: str | None = Header(None, max_length=100),
             jobs: JobManager = Depends(get_jobs), store: Store = Depends(get_store), user: UserPublic = Depends(current_user)) -> dict:
    if body.project_id and not _own(store.get_project(body.project_id), user):
        raise AppError(ErrorCode.NOT_FOUND, "Project not found.", 404)
    # idempotency keys are namespaced per user so one account can never receive another's job
    job = jobs.submit(body.requirements, body.project_id, f"{user.id}:{idempotency_key}" if idempotency_key else None,
                      owner_id=user.id, free_place=body.free_place)
    return {"job_id": job["id"], "state": job["state"]}


@router.post("/jobs/{job_id}/free-placement", tags=["jobs"], status_code=202, dependencies=[Depends(rate_limit)])
def free_placement_from_job(job_id: str, idempotency_key: str | None = Header(None, max_length=100),
                            jobs: JobManager = Depends(get_jobs), store: Store = Depends(get_store),
                            user: UserPublic = Depends(current_user)) -> dict:
    """A follow-up generation from the SAME requirements as this job, planned only by the opt-in free-placement
    proposer (experimental). The original job and the project's plans are not touched."""
    job = _own(store.get_job(job_id), user)
    if not job or not job.get("requirements"):
        raise AppError(ErrorCode.NOT_FOUND, "Job not found.", 404)
    try:
        requirements = RequirementsInput.model_validate(job["requirements"])
    except ValueError:
        raise AppError(ErrorCode.INVALID_INPUT, "This job's requirements can no longer be read.", 422)
    follow = jobs.submit(requirements, job.get("project_id"), f"{user.id}:{idempotency_key}" if idempotency_key else None,
                         owner_id=user.id, free_place=True)
    return {"job_id": follow["id"], "state": follow["state"]}


@router.get("/jobs/{job_id}", tags=["jobs"])
def get_job(job_id: str, store: Store = Depends(get_store), user: UserPublic = Depends(current_user)) -> dict:
    job = _own(store.get_job(job_id), user)
    if not job:
        raise AppError(ErrorCode.NOT_FOUND, "Job not found.", 404)
    job.pop("requirements", None)
    return _public(job)


@router.post("/jobs/{job_id}/cancel", tags=["jobs"])
def cancel_job(job_id: str, jobs: JobManager = Depends(get_jobs), store: Store = Depends(get_store), user: UserPublic = Depends(current_user)) -> dict:
    if not _own(store.get_job(job_id), user):
        raise AppError(ErrorCode.NOT_FOUND, "Job not found.", 404)
    return {"cancelled": jobs.cancel(job_id)}


# ---------------------------------------------------------------- plans
def _load(store: Store, plan_id: str, version: int | None, user: UserPublic) -> tuple[dict, Candidate]:
    row = _own(store.get_plan(plan_id, version), user)
    if not row:
        raise AppError(ErrorCode.NOT_FOUND, "Plan (version) not found.", 404)
    return row, Candidate.model_validate(row["candidate"])


@router.get("/plans/{plan_id}", tags=["plans"])
def get_plan(plan_id: str, version: int | None = Query(None, ge=1), store: Store = Depends(get_store),
             user: UserPublic = Depends(current_user)) -> dict:
    row, cand = _load(store, plan_id, version, user)
    return {"plan_id": plan_id, "version": row["version"], "project_id": row["project_id"],
            "versions": store.plan_versions(plan_id), "candidate": cand.model_dump(mode="json"),
            "summary": candidate_summary(cand, plan_id, row["version"], with_previews=False)}


def _opts(dimensions: bool, labels: bool, north_arrow: bool, setbacks: bool, zones: bool = False,
          structure: bool = False) -> DrawOptions:
    return DrawOptions(dimensions=dimensions, labels=labels, north_arrow=north_arrow, setbacks=setbacks, zone_grid=zones,
                       structure=structure)


@router.get("/plans/{plan_id}/svg", tags=["plans"])
def plan_svg(plan_id: str, level: int = 0, version: int | None = Query(None, ge=1), dimensions: bool = True,
             labels: bool = True, north_arrow: bool = True, setbacks: bool = True, zones: bool = False,
             structure: bool = False, store: Store = Depends(get_store), user: UserPublic = Depends(current_user)) -> Response:
    _row, cand = _load(store, plan_id, version, user)
    if cand.plan.floor(level) is None:
        raise AppError(ErrorCode.NOT_FOUND, "Floor not found.", 404)
    svg = render_floor_svg(cand.plan, level, _opts(dimensions, labels, north_arrow, setbacks, zones, structure))
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@router.post("/plans/{plan_id}/validate", tags=["plans"])
def revalidate(plan_id: str, version: int | None = Query(None, ge=1), store: Store = Depends(get_store),
               user: UserPublic = Depends(current_user)) -> dict:
    _row, cand = _load(store, plan_id, version, user)
    return validate_plan(cand.plan, cand.plan.required_rooms).model_dump(mode="json")


@router.post("/plans/{plan_id}/edits", tags=["plans"])
def edit_plan(plan_id: str, body: EditRequest, store: Store = Depends(get_store), user: UserPublic = Depends(current_user)) -> dict:
    row, cand = _load(store, plan_id, body.base_version, user)
    if body.expect_latest:
        latest = store.get_plan(plan_id)
        if latest and latest["version"] != body.base_version:
            raise AppError(ErrorCode.CONFLICT, f"The plan changed since (now version {latest['version']}). Reload to edit the latest version.",
                           409, details={"latest_version": latest["version"]})
    new = apply_edit(cand, body.command)
    note = body.command.type.replace("_", " ")
    version = store.save_plan_version(plan_id, new.model_dump(mode="json"), project_id=row["project_id"],
                                      job_id=row["job_id"], note=note, owner_id=user.id)
    return {"plan_id": plan_id, "version": version, "versions": store.plan_versions(plan_id),
            "candidate": new.model_dump(mode="json"),
            "summary": candidate_summary(new, plan_id, version, with_previews=False)}


class RestoreRequest(BaseModel):
    from_version: int = Field(ge=1)
    #: the version on screen; refused (409) when the plan has moved on since
    base_version: int = Field(ge=1)


@router.post("/plans/{plan_id}/restore", tags=["plans"])
def restore_plan(plan_id: str, body: RestoreRequest, store: Store = Depends(get_store), user: UserPublic = Depends(current_user)) -> dict:
    """A new version equal to an earlier one (the 3D workspace's undo / redo of a geometry edit). History is never
    rewritten: the restored plan is a new version that says which one it restores."""
    row, _ = _load(store, plan_id, None, user)
    if row["version"] != body.base_version:
        raise AppError(ErrorCode.CONFLICT, f"The plan changed since (now version {row['version']}).", 409,
                       details={"latest_version": row["version"]})
    old_row, old = _load(store, plan_id, body.from_version, user)
    version = store.save_plan_version(plan_id, old.model_dump(mode="json"), project_id=row["project_id"], job_id=row["job_id"],
                                      note=f"restored version {body.from_version}", owner_id=user.id)
    return {"plan_id": plan_id, "version": version, "versions": store.plan_versions(plan_id),
            "candidate": old.model_dump(mode="json"), "summary": candidate_summary(old, plan_id, version, with_previews=False)}


# ---------------------------------------------------------------- how a plan looks (its design document)
@router.get("/plans/{plan_id}/design", tags=["design"])
def get_design(plan_id: str, store: Store = Depends(get_store), user: UserPublic = Depends(current_user)) -> dict:
    """The plan's design document (themes, finishes, furniture, saved views), or an empty one at version 0. It is
    separate from the plan's geometry versions: saving a design never creates a plan version."""
    row, _cand = _load(store, plan_id, None, user)
    saved = store.get_design(plan_id)
    if saved is None:
        return {"plan_id": plan_id, "design_version": 0, "plan_version": row["version"], "design": None, "updated_at": None}
    return {k: v for k, v in saved.items() if k != "owner_id"}


@router.put("/plans/{plan_id}/design", tags=["design"])
def put_design(plan_id: str, body: DesignPut, store: Store = Depends(get_store), user: UserPublic = Depends(current_user)) -> dict:
    """Save the design as a new design version. Refused (409) when another save came first, so a stale browser tab
    never overwrites newer work; refused (422) when it names anything outside the trusted catalogue."""
    row, _cand = _load(store, plan_id, None, user)
    if body.plan_version > row["version"]:
        raise AppError(ErrorCode.INVALID_INPUT, "That plan version does not exist.", 422)
    version = store.save_design(plan_id, body.base_design_version, body.plan_version, body.design.model_dump(mode="json",
                                exclude_none=True), user.id)
    if version is None:
        current = store.get_design(plan_id)
        raise AppError(ErrorCode.CONFLICT, "The design was changed elsewhere (another tab or device). Reload to see it.",
                       409, details={"design_version": current["design_version"] if current else 0})
    saved = store.get_design(plan_id)
    return {k: v for k, v in saved.items() if k != "owner_id"}  # type: ignore[union-attr]


@router.get("/plans/{plan_id}/report", tags=["plans"])
def plan_report(plan_id: str, version: int | None = Query(None, ge=1), store: Store = Depends(get_store),
                user: UserPublic = Depends(current_user)) -> dict:
    row, cand = _load(store, plan_id, version, user)
    return {"plan_id": plan_id, "version": row["version"], "validation": cand.validation.model_dump(mode="json"),
            "vastu": cand.vastu.model_dump(mode="json"), "score": cand.score.model_dump(mode="json"),
            "assumptions": cand.plan.assumptions, "dimension_convention": cand.plan.dimension_convention}


@router.get("/plans/{plan_id}/exports/{fmt}", tags=["exports"])
def export_plan(plan_id: str, fmt: str, version: int | None = Query(None, ge=1),
                levels: str | None = Query(None, description="Comma-separated floor levels, default all"),
                page: str = Query("A3"), dimensions: bool = True, labels: bool = True, north_arrow: bool = True,
                setbacks: bool = True, report: bool = True, store: Store = Depends(get_store),
                user: UserPublic = Depends(current_user)) -> Response:
    row, cand = _load(store, plan_id, version, user)
    plan = cand.plan
    lv = None
    if levels:
        try:
            lv = [int(x) for x in levels.split(",") if x.strip()]
        except ValueError:
            raise AppError(ErrorCode.INVALID_INPUT, "levels must be comma-separated integers.", 422)
        if any(plan.floor(x) is None for x in lv):
            raise AppError(ErrorCode.NOT_FOUND, "Floor not found.", 404)
    opts = _opts(dimensions, labels, north_arrow, setbacks)
    base = f"floor-plan-{plan_id[:8]}-v{row['version']}"
    try:
        if fmt == "svg":
            if lv and len(lv) == 1:
                content = render_floor_svg(plan, lv[0], opts, title=True).encode()
            else:
                content = render_building_svg(plan, opts).encode()
            media, ext = "image/svg+xml", "svg"
        elif fmt == "pdf":
            if page not in PAGES:
                raise AppError(ErrorCode.INVALID_INPUT, f"page must be one of {list(PAGES)}", 422)
            content = render_pdf(plan, lv, page=page, opts=opts, candidate=cand, include_report=report,
                                 version=row["version"])
            media, ext = "application/pdf", "pdf"
        elif fmt == "dxf":
            content = render_dxf(plan, lv, opts)
            media, ext = "application/dxf", "dxf"
        elif fmt == "json":
            content = cand.model_dump_json(indent=2).encode()
            media, ext = "application/json", "json"
        else:
            raise AppError(ErrorCode.UNSUPPORTED_FEATURE, f"Unsupported export format '{fmt}'.", 404)
    except AppError:
        raise
    except Exception:
        raise AppError(ErrorCode.EXPORT_FAILED, "Export failed. Please retry or choose another format.", 500)
    return Response(content, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{base}.{ext}"',
                             "X-Plan-Version": str(row["version"])})


# ---------------------------------------------------------------- AI-guided Vastu placement
class RecommendRequest(BaseModel):
    provider: str = Field("auto", pattern="^(auto|openai|ollama|rules)$")


class GuidedRequest(BaseModel):
    recommendation_id: str = Field(max_length=64)
    # the strategy as the user accepted it (they may have edited zones on the review cards); validated again here
    strategy: dict | None = None


class FeedbackRequest(BaseModel):
    """What the user says about a recommendation. The server adds what was measured (recommended against actual, the
    comparison with the normal generation, the known conflicts); nothing about the user or the project is kept."""
    rating: int | None = Field(None, ge=1, le=5)
    comment: str | None = Field(None, max_length=500)
    useful: bool | None = None
    reason: str | None = Field(None, max_length=300)


class RejectRequest(BaseModel):
    reason: str | None = Field(None, max_length=300)


def _job_requirements(store: Store, job_id: str, user: UserPublic) -> tuple[dict, RequirementsInput]:
    job = _own(store.get_job(job_id), user)
    if not job or not job.get("requirements"):
        raise AppError(ErrorCode.NOT_FOUND, "Job not found.", 404)
    try:
        return job, RequirementsInput.model_validate(job["requirements"])
    except ValueError:
        raise AppError(ErrorCode.INVALID_INPUT, "This job's requirements can no longer be read.", 422)


def _rec_public(rec: dict) -> dict:
    return {k: v for k, v in rec.items() if k != "owner_id"}


@router.post("/jobs/{job_id}/vastu-recommendations", tags=["ai-vastu"], status_code=201,
             dependencies=[Depends(rate_limit)])
async def vastu_recommendations(job_id: str, body: RecommendRequest | None = None,
                                settings: Settings = Depends(get_settings_dep), store: Store = Depends(get_store),
                                user: UserPublic = Depends(current_user)) -> dict:
    """Step 1 of AI-guided placement: a structured, validated strategy (zones, areas, adjacencies, conflicts) for this
    job's brief. Recommends only: nothing is planned until the user accepts it. Works without any AI key (rules)."""
    job, inp = _job_requirements(store, job_id, user)
    rec = await VR.recommend(inp, settings, (body or RecommendRequest()).provider)
    saved = store.create_recommendation(job_id, job.get("project_id"), user.id, rec)
    return {**_rec_public(saved), "brief": rec["brief"]}


@router.get("/jobs/{job_id}/vastu-recommendations", tags=["ai-vastu"])
def list_vastu_recommendations(job_id: str, store: Store = Depends(get_store),
                               user: UserPublic = Depends(current_user)) -> list[dict]:
    _job_requirements(store, job_id, user)
    return [_rec_public(r) for r in store.recommendations_for_job(job_id) if r["owner_id"] == user.id]


@router.post("/jobs/{job_id}/ai-vastu-guided", tags=["ai-vastu"], status_code=202, dependencies=[Depends(rate_limit)])
def ai_vastu_guided(job_id: str, body: GuidedRequest, idempotency_key: str | None = Header(None, max_length=100),
                    jobs: JobManager = Depends(get_jobs), store: Store = Depends(get_store),
                    user: UserPublic = Depends(current_user)) -> dict:
    """Step 2: the user accepted a strategy. The deterministic engine plans the same brief with the anchor-priority
    profile and the strategy's zones; the plans are validated and graded like any other."""
    job, inp = _job_requirements(store, job_id, user)
    rec = _own(store.get_recommendation(body.recommendation_id), user)
    if not rec or rec["job_id"] != job_id:
        raise AppError(ErrorCode.NOT_FOUND, "Recommendation not found.", 404)
    if rec["status"] != "proposed":
        if rec.get("guided_job_id"):  # (a repeated click: the job it already started)
            return {"job_id": rec["guided_job_id"], "state": "queued", "recommendation_id": rec["id"]}
        raise AppError(ErrorCode.INPUT_CONFLICT, "This recommendation was already answered.", 409)
    brief = VR.strategy_brief(inp)
    strategy, notes = VR.validate_strategy(body.strategy or rec["strategy"], brief)
    if not store.accept_recommendation(rec["id"], strategy.model_dump(mode="json")):
        raise AppError(ErrorCode.INPUT_CONFLICT, "This recommendation was already answered.", 409)
    guided = VR.guided_requirements(inp, strategy)
    try:
        follow = jobs.submit(guided, job.get("project_id"),
                             f"{user.id}:{idempotency_key}" if idempotency_key else None, owner_id=user.id)
    except BaseException:
        store.set_recommendation(rec["id"], status="proposed")  # (busy: the user may try again)
        raise
    store.set_recommendation(rec["id"], guided_job_id=follow["id"], notes_json=json.dumps([*rec["notes"], *notes]))
    return {"job_id": follow["id"], "state": follow["state"], "recommendation_id": rec["id"]}


@router.post("/vastu-recommendations/{rec_id}/reject", tags=["ai-vastu"])
def reject_vastu_recommendation(rec_id: str, body: RejectRequest | None = None, store: Store = Depends(get_store),
                                user: UserPublic = Depends(current_user)) -> dict:
    rec = _own(store.get_recommendation(rec_id), user)
    if not rec:
        raise AppError(ErrorCode.NOT_FOUND, "Recommendation not found.", 404)
    if rec["status"] == "proposed":
        reason = body.reason if body and body.reason else None
        store.set_recommendation(rec_id, status="rejected",
                                 **({"feedback": {"accepted": False, "reason": reason,
                                                  "conflicts": _conflict_codes(rec)}} if reason else {}))
    return _rec_public(store.get_recommendation(rec_id))  # type: ignore[arg-type]


def _conflict_codes(rec: dict) -> list[str]:
    return sorted({c.get("code") or "PROVIDER_NOTE" for c in (rec.get("strategy") or {}).get("conflicts", [])})


def _first_option(store: Store, job_id: str | None) -> tuple[str | None, dict | None]:
    """A job's state and its first option's stored plan row (None until it has one)."""
    if not job_id:
        return None, None
    job = store.get_job(job_id) or {}
    cands = ((job.get("result") or {}).get("candidates") or []) if job.get("state") == "completed" else []
    return job.get("state"), (store.get_plan(cands[0]["plan_id"]) if cands else None)


@router.post("/vastu-recommendations/{rec_id}/baseline", tags=["ai-vastu"], status_code=202,
             dependencies=[Depends(rate_limit)])
def vastu_recommendation_baseline(rec_id: str, idempotency_key: str | None = Header(None, max_length=100),
                                  jobs: JobManager = Depends(get_jobs), store: Store = Depends(get_store),
                                  user: UserPublic = Depends(current_user)) -> dict:
    """Plan the same brief normally (same profile, strength and search budget, no strategy), so the guided plan can be
    measured against it. Asked for on demand: it is a second plan search."""
    rec = _own(store.get_recommendation(rec_id), user)
    if not rec:
        raise AppError(ErrorCode.NOT_FOUND, "Recommendation not found.", 404)
    if rec["status"] != "accepted" or not rec.get("guided_job_id"):
        raise AppError(ErrorCode.INPUT_CONFLICT, "Accept the recommendation first.", 409)
    if rec.get("baseline_job_id"):
        return {"job_id": rec["baseline_job_id"], "recommendation_id": rec_id}
    job, inp = _job_requirements(store, rec["job_id"], user)
    follow = jobs.submit(VR.baseline_requirements(inp), job.get("project_id"),
                         f"{user.id}:{idempotency_key}:baseline" if idempotency_key else None, owner_id=user.id)
    store.set_recommendation(rec_id, baseline_job_id=follow["id"])
    return {"job_id": follow["id"], "state": follow["state"], "recommendation_id": rec_id}


@router.get("/vastu-recommendations/{rec_id}", tags=["ai-vastu"])
def get_vastu_recommendation(rec_id: str, store: Store = Depends(get_store),
                             user: UserPublic = Depends(current_user)) -> dict:
    """The recommendation, and once its guided job has plans, recommended against actual on the first option."""
    rec = _own(store.get_recommendation(rec_id), user)
    if not rec:
        raise AppError(ErrorCode.NOT_FOUND, "Recommendation not found.", 404)
    return _with_outcome(store, rec)


def _with_outcome(store: Store, rec: dict) -> dict:
    """The recommendation with what was measured: recommended against actual on the guided job's first option, and,
    once the normal generation has run, the comparison with it (``uplift``)."""
    out = {**_rec_public(rec), "comparison": None, "guided_job_state": None, "baseline_job_state": None, "uplift": None}
    state, row = _first_option(store, rec.get("guided_job_id"))
    out["guided_job_state"] = state
    if row:
        guided = Candidate.model_validate(row["candidate"])
        strategy = LayoutStrategy.model_validate(rec["strategy"])
        out["comparison"] = {"plan_id": row["plan_id"], "version": row["version"], **VR.compare(strategy, guided)}
        bstate, brow = _first_option(store, rec.get("baseline_job_id"))
        out["baseline_job_state"] = bstate
        if brow:
            out["uplift"] = {"plan_id": brow["plan_id"],
                             **VR.uplift(guided, Candidate.model_validate(brow["candidate"]))}
    return out


@router.post("/vastu-recommendations/{rec_id}/feedback", tags=["ai-vastu"])
def vastu_recommendation_feedback(rec_id: str, body: FeedbackRequest, store: Store = Depends(get_store),
                                  user: UserPublic = Depends(current_user)) -> dict:
    rec = _own(store.get_recommendation(rec_id), user)
    if not rec:
        raise AppError(ErrorCode.NOT_FOUND, "Recommendation not found.", 404)
    measured = _with_outcome(store, rec)
    cmp, up = measured["comparison"], measured["uplift"]
    outcome = {
        "followed": cmp["followed"] if cmp else None, "total": cmp["total"] if cmp else None,
        "rooms": [{"room_type": r["room_type"], "level": r["level"], "recommended": r["recommended"],
                   "actual": r["actual"], "status": r["status"]} for r in (cmp["rooms"] if cmp else [])],
        "entrance": cmp["entrance"] if cmp else None,
        "uplift": up["verdict"] if up else None,
    }
    store.set_recommendation(rec_id, feedback={**body.model_dump(), "accepted": rec["status"] == "accepted",
                                               "conflicts": _conflict_codes(rec), "outcome": outcome})
    return {"ok": True}
