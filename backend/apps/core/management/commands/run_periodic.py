"""Run one of the Celery beat jobs once, in this process.

For deployments without a broker (the tunnel deployment runs these from systemd timers). With
Redis and Celery beat available, beat runs them instead; running both is harmless because both
jobs are idempotent.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils.module_loading import import_string

JOBS = {
    entry["task"]: path
    for entry, path in [
        (settings.CELERY_BEAT_SCHEDULE["sweep-due-notifications"], "apps.notifications.tasks.sweep_due_notifications"),
        (settings.CELERY_BEAT_SCHEDULE["purge-idempotency-records"], "apps.core.tasks.purge_idempotency_records"),
    ]
}


class Command(BaseCommand):
    help = "Run a periodic job once: " + ", ".join(sorted(JOBS))

    def add_arguments(self, parser):
        parser.add_argument("job", choices=sorted(JOBS))

    def handle(self, *args, job, **options):
        if job not in JOBS:
            raise CommandError(f"Unknown job {job}")
        result = import_string(JOBS[job])()  # call the task function directly, no broker
        self.stdout.write(f"{job}: {result}")
