"""Production refuses to boot with secrets copied unchanged from .env.example."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[3]
GOOD = {
    "DJANGO_ENV": "production",
    "DJANGO_SECRET_KEY": "x" * 64,
    "POSTGRES_PASSWORD": "a-real-database-password",
    "DJANGO_ALLOWED_HOSTS": "example.com",
}


def boot(**overrides) -> subprocess.CompletedProcess:
    env = {**os.environ, **GOOD, **overrides}
    return subprocess.run(
        [sys.executable, "-c", "import config.settings"], cwd=BACKEND, env=env, capture_output=True, text=True
    )


def test_real_values_boot():
    assert boot().returncode == 0


@pytest.mark.parametrize(
    "overrides,name",
    [
        (
            {"DJANGO_SECRET_KEY": "change-me-to-a-long-random-string-but-still-the-placeholder-value"},
            "DJANGO_SECRET_KEY",
        ),
        ({"DJANGO_SECRET_KEY": "short"}, "DJANGO_SECRET_KEY"),
        ({"DJANGO_SECRET_KEY": ""}, "DJANGO_SECRET_KEY"),
        ({"POSTGRES_PASSWORD": "change-me"}, "POSTGRES_PASSWORD"),
        ({"POSTGRES_PASSWORD": ""}, "POSTGRES_PASSWORD"),
    ],
)
def test_placeholders_are_refused(overrides, name):
    result = boot(**overrides)
    assert result.returncode != 0 and name in result.stderr


def test_console_email_is_refused_in_production():
    # It would print invitation links and customer addresses into production logs.
    result = boot(EMAIL_BACKEND="console")
    assert result.returncode != 0 and "EMAIL_BACKEND" in result.stderr


def test_production_email_defaults_to_disabled():
    env = {k: v for k, v in {**os.environ, **GOOD}.items() if k != "EMAIL_BACKEND"}
    result = subprocess.run(
        [sys.executable, "-c", "import config.settings as s; print(s.EMAIL_BACKEND)"],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "django.core.mail.backends.dummy.EmailBackend"


def test_database_cache_can_be_chosen_without_redis():
    env = {k: v for k, v in {**os.environ, **GOOD, "DJANGO_CACHE": "database"}.items() if k != "REDIS_URL"}
    result = subprocess.run(
        [sys.executable, "-c", "import config.settings as s; print(s.CACHES['default']['BACKEND'])"],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "django.core.cache.backends.db.DatabaseCache"
