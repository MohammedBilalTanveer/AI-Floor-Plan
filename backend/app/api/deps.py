from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.persistence.store import Store
from app.services.jobs import JobManager


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_store(request: Request) -> Store:
    return request.app.state.store


def get_jobs(request: Request) -> JobManager:
    return request.app.state.jobs


class RateLimiter:
    """Small in-memory sliding-window limiter for expensive endpoints."""

    def __init__(self) -> None:
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str, limit: int, window: float = 60.0) -> None:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                raise AppError(ErrorCode.RATE_LIMITED, "Too many requests. Please wait a moment.", 429)
            q.append(now)


def rate_limit(request: Request) -> None:
    limiter: RateLimiter = request.app.state.limiter
    client = request.client.host if request.client else "anon"
    limiter.check(f"{client}:{request.url.path}", request.app.state.settings.rate_limit_per_minute)
