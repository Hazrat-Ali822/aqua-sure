"""Settings for a public test deployment, such as PythonAnywhere's free plan, on SQLite.

The security settings match production, but SQLite is accepted for a small group of testers.
Production stays PostgreSQL-only (see production.py).

Only synthetic test data belongs here. SQLite has no row-level locks, and the append-only
triggers on posted records exist only on PostgreSQL. Real customer, payroll and financial
data goes on the production deployment.
"""

from django.core.exceptions import ImproperlyConfigured

from .base import *

DEBUG = False
SECRET_KEY = env("DJANGO_SECRET_KEY")
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

_engine = DATABASES["default"]["ENGINE"]
if _engine == "django.db.backends.sqlite3":
    DATABASES["default"]["OPTIONS"] = {
        # Each transaction takes the write lock at its start, so concurrent postings queue in
        # order rather than failing halfway with "database is locked".
        "transaction_mode": "IMMEDIATE",
        "timeout": 20,
    }
elif _engine != "django.db.backends.postgresql":
    raise ImproperlyConfigured("The test deployment supports SQLite or PostgreSQL only; MySQL is not tested.")

# The host's front end does HTTPS (on PythonAnywhere, the "Force HTTPS" switch on the Web tab).
# The app redirects to HTTPS itself only when told to, because some hosts do not pass the
# X-Forwarded-Proto header the redirect needs, and the redirect would then loop.
if NUM_PROXIES > 0:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=False)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
# A test site on a shared host name: no HSTS unless it is asked for.
SECURE_HSTS_SECONDS = env.int("DJANGO_HSTS_SECONDS", default=0)

# Rate limits must hold across web workers. Run `manage.py createcachetable` on deploy.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
    }
}

STORAGES["staticfiles"] = {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}
