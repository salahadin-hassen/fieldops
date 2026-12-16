"""Request context: request id, timing and a PII-free access log line."""

import contextvars
import logging
import time
import uuid

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
logger = logging.getLogger("fieldops.request")


def _clean_request_id(value: str | None) -> str:
    try:
        return str(uuid.UUID(value)) if value else str(uuid.uuid4())
    except ValueError:
        return str(uuid.uuid4())


class RequestContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = _clean_request_id(request.headers.get("X-Request-ID"))
        token = request_id_var.set(request_id)
        request.request_id = request_id
        started = time.monotonic()
        try:
            response = self.get_response(request)
        finally:
            request_id_var.reset(token)
        response["X-Request-ID"] = request_id
        match = getattr(request, "resolver_match", None)
        user = getattr(request, "user", None)
        membership = getattr(request, "membership", None)
        logger.info(
            "request",
            extra={
                "request_id": request_id,
                "method": request.method,
                # Route template only (e.g. orgs/<slug:org_slug>/customers/<uuid:pk>/): never the
                # concrete path or query string, which can carry search terms with customer PII.
                "route": match.route.replace("^", "").replace("$", "") if match else "unresolved",
                "status": response.status_code,
                "duration_ms": round((time.monotonic() - started) * 1000, 1),
                "user_id": user.pk if user is not None and user.is_authenticated else None,
                "org_id": str(membership.organization_id) if membership else None,
            },
        )
        return response
