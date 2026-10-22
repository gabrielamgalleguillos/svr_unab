#!/usr/bin/env python
"""Utilidad de línea de comandos de Django para el SVR."""
import os
import sys


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "svr.settings.local")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
