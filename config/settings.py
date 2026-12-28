"""Django settings. Everything that varies between environments comes from variables."""

from pathlib import Path

from config.env import env_bool, env_int, env_list, env_str
from config.version import NAME, VERSION

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = env_str("DJANGO_SECRET_KEY")
DEBUG = env_bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "rest_framework",
    "drf_spectacular",
    "drf_spectacular_sidecar",
    "apps.datasets",
    "apps.ingestion",
    "apps.observations",
    "apps.validation",
    "apps.preservation",
    "apps.api",
    "apps.dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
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
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env_str("POSTGRES_DB"),
        "USER": env_str("POSTGRES_USER"),
        "PASSWORD": env_str("POSTGRES_PASSWORD"),
        "HOST": env_str("POSTGRES_HOST", default="localhost"),
        "PORT": env_str("POSTGRES_PORT", default="5432"),
        # Fail quickly when the database is unreachable, so /health/ can answer.
        "OPTIONS": {"connect_timeout": 3},
    }
}
# Packages are restored into this separate database, never into the main one.
DATABASES["restored"] = DATABASES["default"] | {
    "NAME": env_str("RESTORE_DB", default=f"{DATABASES['default']['NAME']}_restored")
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "admin:login"
LOGOUT_REDIRECT_URL = "dashboard:overview"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Raw archives and preservation packages live here, outside the source tree and database.
DATA_DIR = Path(env_str("DATA_DIR", default=str(BASE_DIR / "data")))
# Original archives of restored packages.
RESTORE_DATA_DIR = DATA_DIR / "restored"

# Data source: a directory of station archives.
DWD_BASE_URL = env_str(
    "DWD_BASE_URL",
    default="https://opendata.dwd.de/climate_environment/CDC/observations_germany/"
    "climate/daily/kl/historical/",
)
DOWNLOAD_TIMEOUT = env_int("DOWNLOAD_TIMEOUT", default=30)  # seconds without any data
DOWNLOAD_ATTEMPTS = env_int("DOWNLOAD_ATTEMPTS", default=3)
DOWNLOAD_MAX_BYTES = env_int("DOWNLOAD_MAX_BYTES", default=20_000_000)
ARCHIVE_MAX_FILES = env_int("ARCHIVE_MAX_FILES", default=100)
ARCHIVE_MAX_UNPACKED_BYTES = env_int("ARCHIVE_MAX_UNPACKED_BYTES", default=100_000_000)

QUALITY_RULES_FILE = Path(
    env_str("QUALITY_RULES_FILE", default=str(BASE_DIR / "apps/validation/rules.toml"))
)

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],  # public and read-only
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_PAGINATION_CLASS": "apps.api.pagination.Pagination",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.api.errors.handle_exception",
}
SPECTACULAR_SETTINGS = {
    "TITLE": NAME,
    "VERSION": VERSION,
    "DESCRIPTION": "Read-only access to preserved climate data. "
    "Data: Deutscher Wetterdienst, CC BY 4.0. Not affiliated with DWD.",
    "SERVE_INCLUDE_SCHEMA": False,
    # Served from this application, so the documentation works without internet access.
    "SWAGGER_UI_DIST": "SIDECAR",
    "SWAGGER_UI_FAVICON_HREF": "SIDECAR",
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "{asctime} {levelname} {name} {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
    },
    "root": {
        "handlers": ["console"],
        "level": env_str("LOG_LEVEL", default="INFO").upper(),
    },
}
