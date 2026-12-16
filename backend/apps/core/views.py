from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.http import JsonResponse
from django.views.decorators.http import require_GET


@require_GET
def healthz(request):
    """Liveness: the process is up and serving."""
    return JsonResponse({"status": "ok"})


@require_GET
def readyz(request):
    """Readiness: the database is reachable and has no unapplied migrations."""
    try:
        executor = MigrationExecutor(connection)
        pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
    except Exception:  # noqa: BLE001 - any DB failure means not ready
        return JsonResponse({"status": "unavailable", "database": "unreachable"}, status=503)
    if pending:
        return JsonResponse({"status": "unavailable", "database": "migrations_pending"}, status=503)
    return JsonResponse({"status": "ok", "database": "ok"})
