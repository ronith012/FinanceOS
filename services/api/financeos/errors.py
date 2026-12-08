"""Stable application error codes, per 04-api-contracts.md."""
from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Carries a stable error code surfaced verbatim in the API error envelope."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.status_code = status_code


class NotFoundError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__("NOT_FOUND", message, details, status_code=404)


class ValidationErrorApp(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__("VALIDATION_ERROR", message, details, status_code=422)


class ConflictError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__("CONFLICT", message, details, status_code=409)


class UnitMismatchError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__("UNIT_MISMATCH", message, details, status_code=409)


class CurrencyMismatchError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__("CURRENCY_MISMATCH", message, details, status_code=409)


class FileTooLargeError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__("FILE_TOO_LARGE", message, details, status_code=413)


class RowLimitExceededError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__("ROW_LIMIT_EXCEEDED", message, details, status_code=413)


class UnsupportedFormatError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__("UNSUPPORTED_FORMAT", message, details, status_code=422)


class ConsentRequiredError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__("CONSENT_REQUIRED", message, details, status_code=403)


class ProviderUnavailableError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__("PROVIDER_UNAVAILABLE", message, details, status_code=503)


class AICitationInvalidError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__("AI_CITATION_INVALID", message, details, status_code=422)
