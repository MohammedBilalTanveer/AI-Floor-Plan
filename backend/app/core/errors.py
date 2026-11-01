"""Stable, user-safe error codes. Never expose stack traces or secrets."""
from enum import Enum
from typing import Any


class ErrorCode(str, Enum):
    MISSING_REQUIRED_FIELD = "MISSING_REQUIRED_FIELD"
    UNIT_AMBIGUOUS = "UNIT_AMBIGUOUS"
    AREA_DIMENSION_MISMATCH = "AREA_DIMENSION_MISMATCH"
    INPUT_CONFLICT = "INPUT_CONFLICT"
    INVALID_INPUT = "INVALID_INPUT"
    UNSUPPORTED_FEATURE = "UNSUPPORTED_FEATURE"
    NO_FEASIBLE_LAYOUT = "NO_FEASIBLE_LAYOUT"
    GEOMETRY_OVERLAP = "GEOMETRY_OVERLAP"
    ROOM_OUTSIDE_FOOTPRINT = "ROOM_OUTSIDE_FOOTPRINT"
    OPENING_INVALID = "OPENING_INVALID"
    MULTI_FLOOR_ALIGNMENT_FAILED = "MULTI_FLOOR_ALIGNMENT_FAILED"
    EDIT_REJECTED = "EDIT_REJECTED"
    EXPORT_FAILED = "EXPORT_FAILED"
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    LLM_OUTPUT_INVALID = "LLM_OUTPUT_INVALID"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    RATE_LIMITED = "RATE_LIMITED"
    GENERATION_TIMEOUT = "GENERATION_TIMEOUT"
    SERVER_BUSY = "SERVER_BUSY"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    # authentication
    UNAUTHENTICATED = "UNAUTHENTICATED"
    TOKEN_EXPIRED = "TOKEN_EXPIRED"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    ACCOUNT_NOT_FOUND = "ACCOUNT_NOT_FOUND"
    USE_GOOGLE_SIGN_IN = "USE_GOOGLE_SIGN_IN"
    EMAIL_TAKEN = "EMAIL_TAKEN"
    WEAK_PASSWORD = "WEAK_PASSWORD"
    ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
    GOOGLE_AUTH_FAILED = "GOOGLE_AUTH_FAILED"
    PROVIDER_NOT_ENABLED = "PROVIDER_NOT_ENABLED"
    SESSION_INVALID = "SESSION_INVALID"
    AUTH_UNAVAILABLE = "AUTH_UNAVAILABLE"


class AppError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        status_code: int = 400,
        *,
        fields: list[str] | None = None,
        object_ids: list[str] | None = None,
        suggestion: str | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.fields = fields or []
        self.object_ids = object_ids or []
        self.suggestion = suggestion
        self.details = details

    def to_dict(self) -> dict:
        return {
            "code": self.code.value,
            "message": self.message,
            "fields": self.fields,
            "object_ids": self.object_ids,
            "suggestion": self.suggestion,
            "details": self.details,
        }
