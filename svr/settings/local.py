"""Ambiente local de desarrollo (localhost)."""
from .base import *  # noqa: F401,F403

INSTALLED_APPS += ["django_extensions"]  # noqa: F405  (runserver_plus con HTTPS)
