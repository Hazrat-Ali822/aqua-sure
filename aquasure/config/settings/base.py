"""Settings shared by every environment. Environment-specific modules import from here."""

from datetime import timedelta
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
if (BASE_DIR / ".env").is_file():
    environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY", default="")
DEBUG = False
ALLOWED_HOSTS: list[str] = []

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "axes",
    "apps.core",
    "apps.accounts",
    "apps.audit",
    "apps.dashboard",
    "apps.offline",
    "apps.website",
    "apps.employees",
    "apps.catalog",
    "apps.materials",
    "apps.suppliers",
    "apps.customers",
    "apps.delivery",
    "apps.inventory",
    "apps.purchases",
    "apps.production",
    "apps.sales",
    "apps.payments",
    "apps.containers",
    "apps.route_sales",
    "apps.accounting",
    "apps.expenses",
    "apps.payroll",
    "apps.commission",
    "apps.reports",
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
    # Runs an entry a device kept offline exactly once (docs/offline-design.md); other requests pass through.
    "apps.offline.middleware.OfflineEntryMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
    # django-axes must be the last middleware.
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.business",
            ],
        },
    },
]

DATABASES = {"default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}")}
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Authentication (SRS FR-001: custom user model from the first migration).
AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "dashboard:home"
LOGOUT_REDIRECT_URL = "accounts:login"

SESSION_COOKIE_AGE = int(timedelta(hours=10).total_seconds())
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# Brute-force protection: lock a username + IP pair (not the username alone, so an attacker
# cannot lock a real user out from elsewhere) after repeated failures.
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = "registration/lockout.html"
AXES_CLIENT_IP_CALLABLE = "apps.core.http.client_ip"

# Number of trusted reverse proxies that append to X-Forwarded-For. 0 means use REMOTE_ADDR.
NUM_PROXIES = env.int("NUM_PROXIES", default=0)

ADMIN_URL = env("DJANGO_ADMIN_URL", default="admin/")

# The installed app keeps pages on the device (docs/offline-design.md, phase 4). These are proposals the owner
# has not confirmed; 0 turns the idle lock or the wipe off.
# Minutes without use before the app asks for the device PIN (only on a device where a PIN was set).
OFFLINE_IDLE_LOCK_MINUTES = max(env.int("OFFLINE_IDLE_LOCK_MINUTES", default=5), 0)
# Days without reaching the server after which the pages saved on the device are deleted.
OFFLINE_WIPE_AFTER_DAYS = max(env.int("OFFLINE_WIPE_AFTER_DAYS", default=7), 0)
# True makes everyone set a PIN before using the app on a device; False leaves it to the person.
OFFLINE_PIN_REQUIRED = env.bool("OFFLINE_PIN_REQUIRED", default=False)

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Karachi"
# One way to show dates on every screen, for example 8 Dec 2026 (apps/core/formats.py does the same).
DATE_FORMAT = "j M Y"
DATETIME_FORMAT = "j M Y, H:i"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# Public contact details for the website; empty values are hidden.
# The phone number falls back to the owner's number, so a blank BUSINESS_PHONE in .env still shows it.
BUSINESS = {
    "phone": env("BUSINESS_PHONE", default="") or "0349 1804120",
    "whatsapp": env("BUSINESS_WHATSAPP", default=""),
    "email": env("BUSINESS_EMAIL", default=""),
    "address": env("BUSINESS_ADDRESS", default=""),
    "hours": env("BUSINESS_HOURS", default=""),
}

# Website enquiry form abuse limit: attempts per client IP per window.
ENQUIRY_RATE_LIMIT = 5
ENQUIRY_RATE_WINDOW_SECONDS = int(timedelta(hours=1).total_seconds())

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {"axes": {"level": "WARNING"}},
}
