"""Registro de accesos: evidencia del flujo «Acceso general» (dispositivo y navegador)."""
import logging
import re

from django.conf import settings

from .models import RegistroAcceso

logger = logging.getLogger(__name__)

RUTAS_EXCLUIDAS = ("/favicon.ico", "/salud/")

_NAVEGADORES = [  # el orden importa: Edge y Opera también dicen «Chrome»
    ("Edge", r"Edg/"), ("Opera", r"OPR/"), ("Samsung Internet", r"SamsungBrowser"),
    ("Chrome", r"Chrome/|CriOS"), ("Firefox", r"Firefox/|FxiOS"), ("Safari", r"Safari/"),
]
_SISTEMAS = [
    ("Android", r"Android"), ("iOS", r"iPhone|iPad|iPod"), ("Windows", r"Windows"),
    ("macOS", r"Mac OS X"), ("Linux", r"Linux"),
]


def describir_user_agent(ua: str) -> tuple[str, str, str]:
    """Devuelve (navegador, sistema operativo, tipo de dispositivo)."""
    navegador = next((n for n, p in _NAVEGADORES if re.search(p, ua)), "Otro")
    sistema = next((n for n, p in _SISTEMAS if re.search(p, ua)), "Otro")
    if re.search(r"iPad|Tablet", ua):
        tipo = "tablet"
    elif re.search(r"Mobi|iPhone|Android", ua):
        tipo = "movil"
    else:
        tipo = "escritorio"
    return navegador, sistema, tipo


def ip_cliente(request) -> str | None:
    # Detrás de cloudflared la IP real llega en CF-Connecting-IP
    return request.META.get("HTTP_CF_CONNECTING_IP") or request.META.get("REMOTE_ADDR")


class RegistroAccesoMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.prefijo_static = "/" + settings.STATIC_URL.lstrip("/")

    def __call__(self, request):
        respuesta = self.get_response(request)
        ruta = request.path
        if ruta.startswith(self.prefijo_static) or ruta in RUTAS_EXCLUIDAS:
            return respuesta
        ua = request.META.get("HTTP_USER_AGENT", "")[:400]
        navegador, sistema, tipo = describir_user_agent(ua)
        usuario = getattr(request, "user", None)
        try:
            RegistroAcceso.objects.create(
                usuario=usuario if usuario is not None and usuario.is_authenticated else None,
                token=getattr(request, "svr_token", None),  # lo asigna la vista verificar/<token>
                ruta=ruta[:255],
                metodo=request.method,
                ip=ip_cliente(request),
                user_agent=ua,
                navegador=navegador,
                sistema_operativo=sistema,
                tipo_dispositivo=tipo,
                codigo_respuesta=respuesta.status_code,
            )
        except Exception:  # el registro nunca debe botar la página
            logger.exception("No se pudo guardar el registro de acceso")
        return respuesta
