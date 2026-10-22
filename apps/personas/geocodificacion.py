"""Geocodificación de domicilios con Nominatim (OpenStreetMap).

Respeta la política de uso de Nominatim: máximo 1 solicitud por segundo y
User-Agent propio. Cada dirección se geocodifica una sola vez, al dar de alta.
"""
import logging
import threading
import time
from dataclasses import dataclass
from decimal import Decimal

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

URL_NOMINATIM = "https://nominatim.openstreetmap.org/search"
_candado = threading.Lock()
_ultima_solicitud = 0.0


@dataclass
class Ubicacion:
    latitud: Decimal
    longitud: Decimal
    precision: str          # ALTA, MEDIA o BAJA (ver Domicilio.Precision)
    nombre: str
    respuesta: dict


def precision_resultado(resultado: dict) -> str:
    """ALTA si Nominatim encontró el número de casa; MEDIA si solo la calle; BAJA si no."""
    direccion = resultado.get("address", {})
    if "house_number" in direccion or resultado.get("addresstype") in ("building", "house"):
        return "ALTA"
    if "road" in direccion or resultado.get("addresstype") in ("road", "street"):
        return "MEDIA"
    return "BAJA"


def _esperar_turno():
    global _ultima_solicitud
    with _candado:
        espera = 1.0 - (time.monotonic() - _ultima_solicitud)
        if espera > 0:
            time.sleep(espera)
        _ultima_solicitud = time.monotonic()


def geocodificar(direccion: str, comuna: str, region: str = "") -> Ubicacion | None:
    """Devuelve la ubicación de la dirección o None si no se encontró o el servicio falló."""
    consulta = ", ".join(p for p in (direccion, comuna, region, "Chile") if p)
    _esperar_turno()
    try:
        respuesta = requests.get(
            URL_NOMINATIM,
            params={"q": consulta, "format": "jsonv2", "countrycodes": "cl",
                    "limit": 1, "addressdetails": 1},
            headers={"User-Agent": settings.NOMINATIM_USER_AGENT},
            timeout=15,
        )
        respuesta.raise_for_status()
        resultados = respuesta.json()
    except (requests.RequestException, ValueError):
        logger.exception("Falló la geocodificación de %s", consulta)
        return None
    if not resultados:
        return None
    r = resultados[0]
    return Ubicacion(
        latitud=Decimal(r["lat"]).quantize(Decimal("0.000001")),
        longitud=Decimal(r["lon"]).quantize(Decimal("0.000001")),
        precision=precision_resultado(r),
        nombre=r.get("display_name", ""),
        respuesta=r,
    )
