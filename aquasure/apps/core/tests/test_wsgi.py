from unittest import mock

from django.test import SimpleTestCase

from config import wsgi


class WsgiApplicationTests(SimpleTestCase):
    def test_server_file_wrapper_is_not_used(self):
        """LiteSpeed's wrapper fails on partial files, which broke every video on the host."""
        environ = {"wsgi.file_wrapper": object(), "PATH_INFO": "/"}
        with mock.patch.object(wsgi, "django_application") as django_application:
            wsgi.application(environ, None)
        django_application.assert_called_once_with({"PATH_INFO": "/"}, None)
