"""Geocodificación de domicilios con OpenStreetMap.

- Nominatim: ubica una dirección completa (alta manual con el botón del mapa y carga CSV).
  Política de uso: máximo 1 solicitud por segundo y User-Agent propio.
- Photon: sugerencias mientras se escribe la dirección. La política de Nominatim prohíbe
  usarlo para autocompletar; Photon está hecho para eso y usa los mismos datos de OSM.
Cada dirección se geocodifica una sola vez, al dar de alta.
"""
import hashlib
import logging
import threading
import time
from dataclasses import dataclass
from decimal import Decimal

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

URL_NOMINATIM = "https://nominatim.openstreetmap.org/search"
URL_PHOTON = "https://photon.komoot.io/api/"
CAJA_CHILE = "-76,-56,-66,-17"  # lon_min, lat_min, lon_max, lat_max (Chile continental)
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


def _sugerencia(feature: dict) -> dict | None:
    p = feature.get("properties", {})
    if p.get("countrycode") != "CL":
        return None
    calle = p.get("street") or p.get("name")
    if not calle:
        return None
    numero = p.get("housenumber")
    direccion = f"{calle} {numero}" if numero else calle
    comuna = p.get("city") or p.get("district") or p.get("locality") or p.get("county") or ""
    region = p.get("state") or ""
    lon, lat = feature["geometry"]["coordinates"]
    return {
        "direccion": direccion.upper(), "comuna": comuna.upper(), "region": region.upper(),
        "lat": round(lat, 6), "lon": round(lon, 6),
        "precision": "ALTA" if numero else "MEDIA",
        "etiqueta": ", ".join(x for x in (direccion, comuna, region) if x).upper(),
    }


CLAVE_PHOTON_CAIDO = "photon:caido"
PAUSA_PHOTON_CAIDO = 120  # segundos sin volver a consultar Photon tras una falla


def sugerir(texto: str, limite: int = 6) -> list[dict] | None:
    """Sugerencias de dirección mientras se escribe (Photon). Se guardan en caché 1 día.

    Devuelve None si el servicio no responde: el formulario avisa que use «Ubicar dirección
    en el mapa» (Nominatim, una consulta por clic). Tras una falla no se reintenta durante
    2 minutos, para no dejar cada tecla esperando a un servicio caído.
    """
    texto = " ".join(texto.split())
    if len(texto) < 4:
        return []
    clave = "photon:" + hashlib.sha256(texto.lower().encode()).hexdigest()
    guardadas = cache.get(clave)
    if guardadas is not None:
        return guardadas
    if cache.get(CLAVE_PHOTON_CAIDO):
        return None
    try:
        respuesta = requests.get(
            URL_PHOTON,
            params=[("q", texto), ("limit", limite * 2), ("bbox", CAJA_CHILE),
                    ("layer", "house"), ("layer", "street")],
            headers={"User-Agent": settings.NOMINATIM_USER_AGENT}, timeout=4)
        respuesta.raise_for_status()
        features = respuesta.json().get("features", [])
    except (requests.RequestException, ValueError):
        logger.warning("Photon no respondió a la búsqueda de sugerencias", exc_info=True)
        cache.set(CLAVE_PHOTON_CAIDO, True, PAUSA_PHOTON_CAIDO)
        return None
    vistas, sugerencias = set(), []
    for feature in features:
        s = _sugerencia(feature)
        if s and s["etiqueta"] not in vistas:
            vistas.add(s["etiqueta"])
            sugerencias.append(s)
    sugerencias = sugerencias[:limite]
    cache.set(clave, sugerencias, 24 * 60 * 60)
    return sugerencias
