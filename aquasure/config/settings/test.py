"""Settings for the automated test suite."""

from .local import *

DEBUG = False
# A fast hasher keeps the suite quick; other environments keep Django's default PBKDF2.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
# Expected 403/404 responses in tests should not print request warnings.
LOGGING["loggers"]["django.request"] = {"level": "ERROR"}
