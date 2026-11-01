"""Error types and stable exit codes.

Every failure surfaces as a :class:`ProgetaError` so the CLI can print one
machine-readable JSON error object and exit with a documented code.
"""

from __future__ import annotations

from enum import IntEnum
from typing import Any


class ExitCode(IntEnum):
    """Process exit codes. These are part of the public interface."""

    OK = 0
    UPSTREAM = 1
    SETUP = 2
    VALIDATION = 3
    POLICY = 4
    INTERNAL = 5


class ProgetaError(Exception):
    """Base class for all expected errors."""

    exit_code: ExitCode = ExitCode.INTERNAL
    reason: str = "internal"

    def __init__(
        self,
        message: str,
        *,
        hint: str | None = None,
        reason: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint
        if reason is not None:
            self.reason = reason
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        error: dict[str, Any] = {
            "exitCode": int(self.exit_code),
            "reason": self.reason,
            "message": self.message,
        }
        if self.hint:
            error["hint"] = self.hint
        error.update(self.details)
        return {"error": error}


class ValidationError(ProgetaError):
    """Invalid user input (bad month, date, absence type, ...)."""

    exit_code = ExitCode.VALIDATION
    reason = "invalidArgument"


class SetupError(ProgetaError):
    """Something local is missing: configuration, optional browser."""

    exit_code = ExitCode.SETUP
    reason = "setupRequired"


class AuthError(SetupError):
    """There is no usable session: not logged in, or it expired."""

    reason = "notLoggedIn"


class PolicyError(ProgetaError):
    """The local policy refused the action."""

    exit_code = ExitCode.POLICY
    reason = "policyDenied"


class ConfirmationRequired(PolicyError):
    """A write was attempted non-interactively without ``--yes``."""

    reason = "confirmationRequired"


class NetworkError(ProgetaError):
    """The service could not be reached."""

    exit_code = ExitCode.UPSTREAM
    reason = "networkError"


class UpstreamError(ProgetaError):
    """Progeta answered with an error or something unexpected."""

    exit_code = ExitCode.UPSTREAM
    reason = "upstreamError"

    def __init__(
        self,
        message: str,
        *,
        http_status: int | None = None,
        hint: str | None = None,
        reason: str | None = None,
    ) -> None:
        details: dict[str, Any] = {}
        if http_status is not None:
            details["httpStatus"] = http_status
        super().__init__(message, hint=hint, reason=reason, details=details)
        self.http_status = http_status
