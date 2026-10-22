"""Ambiente del piloto: el sitio se expone temporalmente con un túnel HTTPS (cloudflared)."""
from .base import *  # noqa: F401,F403
from .base import env

DEBUG = False
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# cloudflared termina el TLS y reenvía la petición a localhost
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 3600
SECURE_REFERRER_POLICY = "same-origin"
