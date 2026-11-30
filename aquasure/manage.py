#!/usr/bin/env python
"""Django command-line entry point for AQUA SURE."""

import os
import sys


def main() -> None:
    default_settings = "config.settings.test" if sys.argv[1:2] == ["test"] else "config.settings.local"
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", default_settings)
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
