"""Start file for shared hosting that runs Python apps with Passenger (cPanel "Setup Python App")."""

from config.wsgi import application

__all__ = ["application"]
