"""Application errors. Each maps to an HTTP status and a stable, machine-readable error code."""

from __future__ import annotations


class AppError(Exception):
    status = 400
    code = "BAD_REQUEST"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        fields: dict[str, str] | None = None,
        reasons: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.fields = fields or {}
        self.reasons = reasons or []

    def body(self) -> dict:
        error: dict = {"code": self.code, "message": self.message}
        if self.fields:
            error["fields"] = [{"field": k, "message": v} for k, v in self.fields.items()]
        if self.reasons:
            error["reasons"] = self.reasons
        return {"error": error}


class Unauthorized(AppError):
    status = 401
    code = "UNAUTHORIZED"


class Forbidden(AppError):
    status = 403
    code = "FORBIDDEN"


class NotFound(AppError):
    status = 404
    code = "NOT_FOUND"


class Conflict(AppError):
    status = 409
    code = "CONFLICT"


class TooLarge(AppError):
    status = 413
    code = "FILE_TOO_LARGE"


class UnsupportedMedia(AppError):
    status = 415
    code = "UNSUPPORTED_FILE_TYPE"


class Invalid(AppError):
    status = 422
    code = "VALIDATION_ERROR"


class TooManyAttempts(AppError):
    status = 429
    code = "TOO_MANY_ATTEMPTS"
