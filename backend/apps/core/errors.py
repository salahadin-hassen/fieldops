"""Domain exceptions and the single API error envelope:

{"error": {"code": str, "message": str, "fields": {field: [messages]}}}
"""

import logging

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.db import IntegrityError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger("fieldops.errors")


class DomainError(exceptions.APIException):
    """Base for business-rule violations raised by services."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"
    default_detail = "The request conflicts with the current state."

    def __init__(self, message: str | None = None, *, code: str | None = None, extra: dict | None = None):
        super().__init__(detail=message or self.default_detail, code=code or self.default_code)
        self.extra = extra or {}


class InvalidTransition(DomainError):
    default_code = "invalid_transition"


class ScheduleConflict(DomainError):
    default_code = "schedule_conflict"


class AlreadyExists(DomainError):
    default_code = "already_exists"


class BusinessRuleViolation(DomainError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "validation_error"


class Forbidden(exceptions.PermissionDenied):
    pass


_DEFAULT_CODES = {
    400: "validation_error",
    401: "not_authenticated",
    403: "permission_denied",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    415: "unsupported_media_type",
    429: "throttled",
}


def _flatten(detail) -> list[str]:
    if isinstance(detail, list):
        return [str(item) for item in detail]
    if isinstance(detail, dict):
        return [f"{k}: {', '.join(_flatten(v))}" for k, v in detail.items()]
    return [str(detail)]


def exception_handler(exc, context):
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()
    elif isinstance(exc, IntegrityError):
        # Constraints are the last line of defence; services translate the expected ones.
        logger.warning("unhandled_integrity_error", extra={"error": exc.__class__.__name__})
        exc = DomainError("The change conflicts with existing data.")

    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # let Django turn it into a 500 and log it

    if isinstance(exc, exceptions.NotAuthenticated | exceptions.AuthenticationFailed):
        response.status_code = status.HTTP_401_UNAUTHORIZED

    code = _DEFAULT_CODES.get(response.status_code, "error")
    message = "Request failed."
    fields: dict = {}
    if isinstance(exc, DomainError):
        code = getattr(exc.detail, "code", None) or exc.default_code
        message = str(exc.detail)
        body = {"error": {"code": code, "message": message, "fields": {}, **exc.extra}}
        return Response(body, status=response.status_code, headers=_keep_headers(response))
    if isinstance(exc, exceptions.ValidationError):
        detail = exc.detail
        if isinstance(detail, dict):
            non_field = detail.get("non_field_errors")
            fields = {k: _flatten(v) for k, v in detail.items() if k != "non_field_errors"}
            message = _flatten(non_field)[0] if non_field else "Some fields are invalid."
        else:
            message = "; ".join(_flatten(detail))
    elif isinstance(exc, exceptions.APIException):
        message = str(exc.detail) if not isinstance(exc.detail, dict | list) else "; ".join(_flatten(exc.detail))
        if isinstance(exc, exceptions.PermissionDenied) and "CSRF" in message:
            code = "csrf_failed"
    return Response(
        {"error": {"code": code, "message": message, "fields": fields}},
        status=response.status_code,
        headers=_keep_headers(response),
    )


def _keep_headers(response) -> dict:
    return {k: v for k, v in response.items() if k in {"Retry-After", "Allow", "WWW-Authenticate"}}
