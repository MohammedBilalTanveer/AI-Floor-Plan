"""FastAPI application entry point: `uvicorn app.main:app --reload`."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.deps import RateLimiter
from app.auth.routes import router as auth_router
from app.auth.security import TokenService
from app.auth.service import AuthService
from app.auth.store import make_store
from app.api.routes import APP_VERSION, router
from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import configure_logging, get_logger
from app.persistence.store import Store
from app.services.jobs import JobManager

log = get_logger("api")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.store = Store(settings.database_target)
        log.info("plan store: %s", app.state.store.backend)
        if settings.reconcile_jobs_on_start:
            n = app.state.store.reconcile_interrupted_jobs()
            if n:
                log.warning("%d job(s) interrupted by the last shutdown were marked failed (retryable)", n)
        app.state.jobs = JobManager(app.state.store, settings)
        app.state.limiter = RateLimiter()
        users = make_store(settings)
        await users.init()
        app.state.auth = AuthService(users, settings, TokenService(settings),
                                     on_first_user=app.state.store.adopt_unowned)
        yield
        app.state.jobs.pool.shutdown(wait=False, cancel_futures=True)
        await users.close()
        app.state.store.close()

    app = FastAPI(title="AI Floor Plan Generator API", version=APP_VERSION, lifespan=lifespan,
                  description="Deterministic concept floor-plan generation. Plans are preliminary design "
                              "concepts, not construction-ready or regulation-approved drawings.")
    origins = [o.strip() for o in settings.frontend_origin.split(",") if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins,
                       allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"],
                       allow_headers=["Content-Type", "Idempotency-Key", "Authorization", "X-Requested-With"],
                       expose_headers=["Content-Disposition", "X-Plan-Version"])

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content={"error": exc.to_dict()})

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        details = [{"loc": [str(x) for x in e["loc"]], "msg": e["msg"]} for e in exc.errors()[:20]]
        return JSONResponse(status_code=422, content={"error": {
            "code": ErrorCode.INVALID_INPUT.value, "message": "Some inputs are invalid.",
            "fields": [".".join(d["loc"][1:]) for d in details], "object_ids": [], "suggestion": None,
            "details": details}})

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception):
        log.exception("unhandled error: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"error": {
            "code": ErrorCode.INTERNAL_ERROR.value, "message": "Something went wrong. Please retry.",
            "fields": [], "object_ids": [], "suggestion": None, "details": None}})

    app.include_router(auth_router, prefix=settings.api_prefix)
    app.include_router(router, prefix=settings.api_prefix)
    return app


app = create_app()
