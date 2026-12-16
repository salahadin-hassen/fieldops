import pytest
from django.core.management import CommandError, call_command

pytestmark = pytest.mark.django_db


def test_purge_job_runs_without_a_broker(capsys):
    call_command("run_periodic", "core.purge_idempotency_records")
    assert "core.purge_idempotency_records: 0" in capsys.readouterr().out


def test_sweep_job_runs_without_a_broker(capsys):
    call_command("run_periodic", "notifications.sweep")
    assert "notifications.sweep: 0" in capsys.readouterr().out


def test_unknown_job_is_rejected():
    with pytest.raises(CommandError):
        call_command("run_periodic", "anything.else")
