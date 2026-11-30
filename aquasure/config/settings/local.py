"""Local development settings. Never use in production."""

from .base import *

DEBUG = True
SECRET_KEY = SECRET_KEY or "django-insecure-local-development-only-do-not-use-in-production"
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
