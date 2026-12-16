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
