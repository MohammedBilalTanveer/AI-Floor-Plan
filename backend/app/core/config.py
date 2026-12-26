from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
LLM_PROVIDERS = frozenset({"openai", "ollama"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"), extra="ignore")

    app_env: str = "development"
    api_prefix: str = "/api/v1"
    frontend_origin: str = "http://localhost:5173"
    database_url: str = "sqlite:///./floor_plans.db"

    # Ordered LLM chain, e.g. "openai,ollama". The offline rules parser is always the last resort;
    # "rules" or "none" alone disables LLMs entirely.
    llm_provider: str = "openai,ollama"
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-4.1-mini"
    openai_base_url: str = "https://api.openai.com/v1"
    openai_timeout_seconds: float = 20.0
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "replace-with-tested-model-tag"
    ollama_timeout_seconds: float = 60.0

    generation_timeout_seconds: float = 120.0
    # one job's whole blocking work (the search, its retries and fallbacks, the narrow-plot run, the fixes checked when
    # nothing fits): every search inside it stops by this many seconds after the job starts (P-1; 0 = no job limit)
    job_time_limit_seconds: float = 300.0
    # at start-up, fail the jobs a previous process left queued or running (API-01). Turn off only when several API
    # processes share one database and run jobs (each would fail the others' live jobs)
    reconcile_jobs_on_start: bool = True
    # (set per job by the job runner: the monotonic clock time every search of that job ends by; never configure it)
    job_deadline_at: float | None = None
    max_candidates: int = 4
    max_layout_trees: int = 240
    solver_time_limit_seconds: float = 10.0
    solver_deterministic_time_per_tree: float = 0.2
    generation_workers: int = 4
    # what the search's time budgets count (planning/workclock.py): "cpu", the CPU time of the search's own threads at the
    # reference machine's pace, so a busy or slower host gives the same plan (it takes longer); "wall", the wall clock
    generation_clock: str = "cpu"
    # with the "cpu" clock: reference seconds per CPU second of this host (2 = twice as fast as the machine the budgets
    # were set on); 0 = time a short benchmark at start-up (about ±15% between processes, so less repeatable)
    generation_speed: float = 1.0
    rate_limit_per_minute: int = 30
    # ---- resource limits for generation (sized for the host: one process, its memory and CPU)
    max_concurrent_jobs: int = 2  # plans generated at the same time; each runs its own solver threads
    max_queued_jobs: int = 20  # jobs allowed to wait behind them; more are turned away with SERVER_BUSY (0 = no limit)
    memory_budget_mb: int = 0  # resident memory the process may use (0 = no limit): new jobs are turned away above it
    job_memory_headroom_mb: int = 80  # what a starting job is expected to need on top of what is resident
    suggest_alternatives: bool = True  # when nothing fits, test likely changes and offer the ones that work
    ceiling_check: bool = True  # after the plans are saved: is this the best Vastu arrangement of the plot? (a note)
    ceiling_time_limit_seconds: float = 60.0  # ... for at most this long, and never while other jobs wait
    free_place_time_limit_seconds: float = 30.0  # the opt-in "free placement" run (planning/free_place.py): at most this long ...
    free_place_extra_floor_seconds: float = 15.0  # ... plus this for each floor above the ground (60 s for a ground floor and two floors)

    narrow_free_seconds: float = 45.0  # a narrow separate-home brief that fails is tried once more, placed freely (services/narrow_free.py), for at most this long (0 = off)

    max_prompt_chars: int = 4000

    # ---- authentication (users and sessions live in MongoDB)
    auth_store: Literal["mongo", "memory"] = "mongo"  # "memory" is for tests only
    mongodb_url: SecretStr = SecretStr("mongodb://localhost:27017")
    mongodb_db: str = "planwright"
    jwt_secret: SecretStr | None = None  # required in production; a per-process random secret is used in development
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    google_client_id: str | None = None  # OAuth 2.0 Web client ID; enables "Sign in with Google"
    cookie_secure: bool = False  # set true behind HTTPS
    auth_rate_limit_per_minute: int = 10
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    @field_validator("llm_provider")
    @classmethod
    def _check_chain(cls, v: str) -> str:
        chain = [p.strip().lower() for p in v.split(",") if p.strip()]
        bad = [p for p in chain if p not in LLM_PROVIDERS | {"rules", "none"}]
        if bad:
            raise ValueError(f"Unknown LLM provider(s) {bad}; use openai, ollama, rules or none")
        return ",".join(chain)

    @property
    def llm_chain(self) -> list[str]:
        """LLM providers to try in order (rules fallback is implicit)."""
        return [p for p in self.llm_provider.split(",") if p in LLM_PROVIDERS]

    @property
    def database_target(self) -> str:
        """What the plan store opens: a PostgreSQL URL as given, or an absolute SQLite file path."""
        url = self.database_url.strip()
        if url.startswith(("postgresql://", "postgres://")):
            return url
        prefix = "sqlite:///"
        if not url.startswith(prefix):
            raise ValueError("DATABASE_URL must start with sqlite:/// or postgresql://")
        raw = url[len(prefix):]
        if raw == ":memory:" or Path(raw).is_absolute():
            return raw
        return str(BACKEND_DIR / raw)  # relative paths resolve against backend/, not the process cwd


@lru_cache
def get_settings() -> Settings:
    return Settings()
