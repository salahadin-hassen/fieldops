"""FieldOps settings. All deploy-specific values come from the environment.

See docs/environment.md for the full reference.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name, default)


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


ENVIRONMENT = env("DJANGO_ENV", "development")
IS_PRODUCTION = ENVIRONMENT == "production"
DEBUG = env_bool("DJANGO_DEBUG", default=not IS_PRODUCTION)

SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if IS_PRODUCTION:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set in production.")
    SECRET_KEY = "insecure-development-only-key-do-not-use-in-production"  # noqa: S105


def _refuse_placeholder(name: str, value: str, min_length: int) -> None:
    """Production must not start with a value copied unchanged from .env.example."""
    if IS_PRODUCTION and ("change-me" in value.lower() or len(value) < min_length):
        raise ImproperlyConfigured(
            f"{name} looks like a placeholder or is too short (minimum {min_length} characters)."
        )


_refuse_placeholder("DJANGO_SECRET_KEY", SECRET_KEY, 50)

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "http://localhost:5173")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "drf_spectacular",
    "apps.core",
    "apps.identity",
    "apps.audit",
    "apps.customers",
    "apps.servicedesk",
    "apps.workorders",
    "apps.billing",
    "apps.notifications",
]

MIDDLEWARE = [
    "apps.core.middleware.RequestContextMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
ADMIN_URL = env("DJANGO_ADMIN_URL", "admin/")
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", "fieldops"),
        "USER": env("POSTGRES_USER", "fieldops"),
        "PASSWORD": env("POSTGRES_PASSWORD", ""),
        "HOST": env("POSTGRES_HOST", "127.0.0.1"),
        "PORT": env("POSTGRES_PORT", "5436"),
        "CONN_MAX_AGE": int(env("POSTGRES_CONN_MAX_AGE", "60")),
        "CONN_HEALTH_CHECKS": True,
        "ATOMIC_REQUESTS": False,
    }
}
_refuse_placeholder("POSTGRES_PASSWORD", DATABASES["default"]["PASSWORD"], 12)

REDIS_URL = env("REDIS_URL")
if REDIS_URL:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}
elif env("DJANGO_CACHE") == "database":
    # No Redis, but several processes: a table in PostgreSQL (`manage.py createcachetable`), so
    # rate limits and the login guard are shared across workers and survive restarts.
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "fieldops_cache"}}
else:
    # Per-process cache: fine for development and tests. Production should set REDIS_URL (or
    # DJANGO_CACHE=database) so rate limits are shared across workers.
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

AUTH_USER_MODEL = "identity.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Sessions, cookies, security headers ------------------------------------------------------
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False  # the SPA reads it to send X-CSRFToken (see ADR-0002)
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

if IS_PRODUCTION:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
    SECURE_HSTS_SECONDS = int(env("DJANGO_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_REDIRECT_EXEMPT = [r"^healthz$", r"^readyz$"]
    # HSTS preload is close to irreversible and belongs to whoever owns the domain; opt in
    # deliberately (docs/deployment.md) rather than by default.
    SILENCED_SYSTEM_CHECKS = ["security.W021"]

# --- REST framework ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPagination",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.core.errors.exception_handler",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": env("THROTTLE_ANON", "60/min"),
        "user": env("THROTTLE_USER", "600/min"),
        "auth": env("THROTTLE_AUTH", "10/min"),
        # Public invitation links: lookups and accepts, per IP (anonymous) or per user.
        "invitation": env("THROTTLE_INVITATION", "20/min"),
        # Sending invitation emails, per owner: keeps FieldOps from being used as a mail relay.
        "invitation_send": env("THROTTLE_INVITATION_SEND", "30/hour"),
    },
    "NUM_PROXIES": int(env("DJANGO_NUM_PROXIES", "0")),
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
}
# Failed sign-ins allowed per account in 15 minutes, from any number of IPs.
LOGIN_FAILURES_PER_ACCOUNT = int(env("LOGIN_FAILURES_PER_ACCOUNT", "10"))
if DEBUG:
    REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"].append("rest_framework.renderers.BrowsableAPIRenderer")

SPECTACULAR_SETTINGS = {
    "TITLE": "FieldOps API",
    "DESCRIPTION": "Multi-tenant field service management. Tenant resources live under /api/v1/orgs/{org_slug}/.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "WorkOrderStatusEnum": "apps.workorders.models.WorkOrderStatus",
        "EstimateStatusEnum": "apps.servicedesk.models.EstimateStatus",
        "RequestStatusEnum": "apps.servicedesk.models.RequestStatus",
        "RoleEnum": "apps.identity.models.Role",
        "ApprovalMethodEnum": "apps.servicedesk.models.ApprovalMethod",
        "LineKindEnum": "apps.servicedesk.models.LineKind",
        "PaymentMethodEnum": "apps.billing.models.PaymentMethod",
        "InvoiceStatusEnum": "apps.billing.models.InvoiceStatus",
        "NotificationStatusEnum": "apps.notifications.models.NotificationStatus",
        "NotificationKindEnum": "apps.notifications.models.NotificationKind",
    },
}

# --- Email ----------------------------------------------------------------------------------
APP_BASE_URL = env("APP_BASE_URL", "http://127.0.0.1:5173")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "FieldOps <no-reply@fieldops.invalid>")
_EMAIL_BACKENDS = {
    "console": "django.core.mail.backends.console.EmailBackend",  # prints to the log; sends nothing
    "disabled": "django.core.mail.backends.dummy.EmailBackend",  # discards; sends nothing
    "smtp": "django.core.mail.backends.smtp.EmailBackend",
}
_email_choice = env("EMAIL_BACKEND", "disabled" if IS_PRODUCTION else "console")
EMAIL_BACKEND = _EMAIL_BACKENDS.get(_email_choice, _email_choice)
if IS_PRODUCTION and EMAIL_BACKEND == _EMAIL_BACKENDS["console"]:
    # The console backend writes whole emails to the log: invitation links (secrets) and customer
    # addresses would end up in production logs.
    raise ImproperlyConfigured("EMAIL_BACKEND=console is not allowed in production; use disabled or smtp.")
EMAIL_HOST = env("EMAIL_HOST", "localhost")
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_TIMEOUT = 10

# --- Celery (notification outbox, ADR-0006) ------------------------------------------------------
CELERY_BROKER_URL = env("CELERY_BROKER_URL", REDIS_URL or "memory://")
# Without a broker (local dev, tests) tasks run inline after commit; production sets REDIS_URL.
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", default=not REDIS_URL)
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_BEAT_SCHEDULE = {
    "sweep-due-notifications": {"task": "notifications.sweep", "schedule": 60.0},
    "purge-idempotency-records": {"task": "core.purge_idempotency_records", "schedule": 24 * 3600.0},
}

# --- Logging ----------------------------------------------------------------------------------
LOG_LEVEL = env("LOG_LEVEL", "INFO")
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"request_context": {"()": "apps.core.logging.RequestContextFilter"}},
    "formatters": {
        "json": {"()": "apps.core.logging.JsonFormatter"},
        "plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": env("LOG_FORMAT", "json"),
            "filters": ["request_context"],
        }
    },
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
    "loggers": {
        # Our request logger replaces Django's, which would log full URLs including query strings.
        "django.request": {"level": "ERROR"},
        "django.server": {"level": "WARNING"},
    },
}
