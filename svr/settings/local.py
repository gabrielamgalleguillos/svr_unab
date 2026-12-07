"""Ambiente local de desarrollo (localhost)."""
from .base import *  # noqa: F401,F403
from .base import env

# Modo túnel: el sitio se expone temporalmente con cloudflared para probar la cámara
# y el GPS desde un celular (HTTPS con certificado válido, sin instalar nada en el teléfono).
# Lo activa scripts/tunel.ps1 con la variable SVR_TUNEL=1.
if env.bool("SVR_TUNEL", default=False):
    DEBUG = False  # el sitio queda accesible desde internet: sin páginas de error detalladas
    ALLOWED_HOSTS += [".trycloudflare.com"]  # noqa: F405
    CSRF_TRUSTED_ORIGINS = ["https://*.trycloudflare.com"]
    # cloudflared termina el TLS y reenvía a localhost indicando el protocolo original
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 3600  # QA-03: igual que en piloto.py; solo se envía por HTTPS
