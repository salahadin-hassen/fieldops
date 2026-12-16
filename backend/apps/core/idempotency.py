"""Idempotency-Key support for operations that must never happen twice, such as recording money
(ADR-0009).

The record row is inserted *inside* the business transaction, before the operation runs. A
concurrent request with the same key blocks on the unique index until the first commits, then
replays its stored response. If the first request fails, its transaction rolls back and takes
the record with it, so a retry runs fresh. Only successful responses are ever stored.
"""

import hashlib
import json
import re
from collections.abc import Callable

from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.response import Response

from .errors import BusinessRuleViolation, DomainError
from .models import IdempotencyRecord

HEADER = "Idempotency-Key"
_KEY = re.compile(r"^[A-Za-z0-9_\-:.]{8,100}$")


class IdempotencyKeyReused(DomainError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_code = "idempotency_key_reused"
    default_detail = "This Idempotency-Key was already used for a different request."


def _fingerprint(request) -> str:
    payload = json.dumps(request.data, sort_keys=True, default=str)
    return hashlib.sha256(f"{request.method} {request.path}\n{payload}".encode()).hexdigest()


def idempotent(request, membership, operation: Callable[[], Response]) -> Response:
    """Run `operation` at most once per (organization, user, Idempotency-Key)."""
    key = request.headers.get(HEADER, "").strip()
    if not _KEY.match(key):
        raise BusinessRuleViolation(
            f"Send an {HEADER} header (8–100 letters, digits, '-', '_', ':' or '.') so retries are safe.",
            code="idempotency_key_required",
        )
    endpoint = f"{request.method} {request.resolver_match.route if request.resolver_match else request.path}"
    fingerprint = _fingerprint(request)
    lookup = {"organization_id": membership.organization_id, "user_id": membership.user_id, "key": key}

    existing = IdempotencyRecord.objects.filter(**lookup).first()
    if existing is not None:
        return _replay(existing, endpoint, fingerprint)

    try:
        with transaction.atomic():
            record = IdempotencyRecord.objects.create(
                **lookup, endpoint=endpoint, request_hash=fingerprint, response_status=0, response_body={}
            )
            response = operation()
            if not 200 <= response.status_code < 300:
                raise _NotStored(response)
            record.response_status = response.status_code
            record.response_body = json.loads(json.dumps(response.data, default=str))
            record.save(update_fields=["response_status", "response_body"])
            return response
    except _NotStored as failed:
        return failed.response
    except IntegrityError:
        # A concurrent request with the same key committed first: replay its result. Any other
        # integrity error came from the operation itself and must surface unchanged.
        winner = IdempotencyRecord.objects.filter(**lookup).first()
        if winner is None:
            raise
        return _replay(winner, endpoint, fingerprint)


def _replay(record: IdempotencyRecord, endpoint: str, fingerprint: str) -> Response:
    if record.endpoint != endpoint or record.request_hash != fingerprint:
        raise IdempotencyKeyReused()
    response = Response(record.response_body, status=record.response_status)
    response["Idempotent-Replayed"] = "true"
    return response


class _NotStored(Exception):
    def __init__(self, response: Response):
        self.response = response
