"""WSGI entry point. Defaults to production settings."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

django_application = get_wsgi_application()


def application(environ, start_response):
    # LiteSpeed's file_wrapper needs a real file descriptor. Part of a file (a Range request, which
    # every video player sends) has none, so the host answered 500. Django then sends it in blocks.
    environ.pop("wsgi.file_wrapper", None)
    return django_application(environ, start_response)
