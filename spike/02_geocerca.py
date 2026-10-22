"""Spike 2: geocodificación con Nominatim y geocerca con Haversine.

Uso:  python 02_geocerca.py
Salida: resultados/geocerca.csv y un resumen en consola.

Respeta la política de uso de Nominatim: 1 solicitud por segundo,
User-Agent propio y caché local (cada dirección se consulta una sola vez).
"""
from __future__ import annotations

import csv
import json
import math
import os
import time
from pathlib import Path

import requests
from geopy.distance import geodesic

BASE = Path(__file__).parent
RESULTADOS = BASE / "resultados"
CACHE = RESULTADOS / "nominatim_cache.json"

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "SVR-spike/0.1 (proyecto de titulo UNAB; uso academico)"
RADIO_TIERRA_M = 6_371_008.8  # radio medio (IUGG)

# Direcciones de edificios públicos o ficticias: ningún dato personal.
DIRECCIONES = [
    "Avenida Libertador Bernardo O'Higgins 1058, Santiago, Chile",
    "Compañía de Jesús 1140, Santiago, Chile",
    "Avenida República 252, Santiago, Chile",
    "Avenida Providencia 1234, Providencia, Chile",
    "Los Leones 567, Providencia, Chile",
    "Avenida Apoquindo 3000, Las Condes, Chile",
    "Avenida Pajaritos 3000, Maipú, Chile",
    "Avenida Brasil 2950, Valparaíso, Chile",
    "Avenida España 1680, Valparaíso, Chile",
    "Barros Arana 1111, Concepción, Chile",
]


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia en metros entre dos coordenadas (modelo esférico)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * RADIO_TIERRA_M * math.asin(math.sqrt(a))


def dentro_geocerca(lat, lon, centro_lat, centro_lon, radio_m) -> tuple[bool, float]:
    d = haversine_m(lat, lon, centro_lat, centro_lon)
    return d <= radio_m, d


def geocodificar(direccion: str, cache: dict, ultima: list[float]) -> dict | None:
    if direccion in cache:
        return cache[direccion]
    espera = 1.0 - (time.monotonic() - ultima[0])
    if espera > 0:
        time.sleep(espera)
    params = {"q": direccion, "format": "jsonv2", "countrycodes": "cl",
              "limit": 1, "addressdetails": 1}
    if os.getenv("NOMINATIM_EMAIL"):
        params["email"] = os.environ["NOMINATIM_EMAIL"]
    r = requests.get(NOMINATIM_URL, params=params,
                     headers={"User-Agent": USER_AGENT}, timeout=20)
    ultima[0] = time.monotonic()
    r.raise_for_status()
    datos = r.json()
    cache[direccion] = datos[0] if datos else None
    return cache[direccion]


def precision_geocodificacion(res: dict) -> str:
    """ALTA si Nominatim encontró el número de casa; MEDIA si solo la calle."""
    direccion = res.get("address", {})
    if "house_number" in direccion or res.get("addresstype") in ("building", "house"):
        return "ALTA"
    if res.get("addresstype") in ("road", "street") or "road" in direccion:
        return "MEDIA"
    return "BAJA"


def prueba_haversine() -> list[dict]:
    """Compara Haversine con la distancia geodésica WGS84 y clasifica puntos sintéticos."""
    centro = (-33.4489, -70.6693)
    filas = []
    for distancia in (30, 90, 150, 1000):
        for rumbo in (0, 45, 90, 180):
            p = geodesic(meters=distancia).destination(centro, rumbo)
            h = haversine_m(centro[0], centro[1], p.latitude, p.longitude)
            filas.append({
                "distancia_real_m": distancia,
                "rumbo": rumbo,
                "haversine_m": round(h, 3),
                "error_m": round(h - distancia, 3),
                "error_pct": round(abs(h - distancia) / distancia * 100, 4),
                "dentro_50": h <= 50,
                "dentro_100": h <= 100,
            })
    return filas


def main() -> None:
    RESULTADOS.mkdir(exist_ok=True)
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}

    print("== Haversine vs. geodésica WGS84 ==")
    filas_h = prueba_haversine()
    for f in filas_h:
        print(f"  {f['distancia_real_m']:>5} m rumbo {f['rumbo']:>3}°  "
              f"haversine={f['haversine_m']:>9.3f}  error={f['error_m']:+.3f} m "
              f"({f['error_pct']:.3f} %)  r50={f['dentro_50']!s:5} r100={f['dentro_100']}")
    max_pct = max(f["error_pct"] for f in filas_h)
    clasif_ok = all(f["dentro_100"] == (f["distancia_real_m"] <= 100)
                    and f["dentro_50"] == (f["distancia_real_m"] <= 50) for f in filas_h)
    print(f"  Error máximo: {max_pct:.3f} %   Clasificación 50/100 m correcta: {clasif_ok}")

    print("\n== Geocodificación Nominatim (1 req/s) ==")
    ultima = [0.0]
    filas_g, n429 = [], 0
    t0 = time.monotonic()
    for d in DIRECCIONES:
        try:
            res = geocodificar(d, cache, ultima)
            estado = "OK" if res else "NO_ENCONTRADA"
        except requests.HTTPError as e:
            res, estado = None, f"HTTP_{e.response.status_code}"
            n429 += e.response.status_code == 429
        fila = {"direccion": d, "estado": estado,
                "lat": res and res["lat"], "lon": res and res["lon"],
                "tipo": res and res.get("addresstype"),
                "precision": res and precision_geocodificacion(res),
                "display_name": res and res.get("display_name")}
        filas_g.append(fila)
        print(f"  [{estado:13}] {fila['precision'] or '-':5} {d}")
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")

    for nombre, filas in (("haversine.csv", filas_h), ("geocerca.csv", filas_g)):
        with open(RESULTADOS / nombre, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=filas[0].keys())
            w.writeheader()
            w.writerows(filas)

    encontradas = sum(f["estado"] == "OK" for f in filas_g)
    precisas = sum(f["precision"] == "ALTA" for f in filas_g)
    print(f"\nResumen: {encontradas}/{len(filas_g)} geocodificadas, "
          f"{precisas} con número de casa, HTTP 429: {n429}, "
          f"tiempo {time.monotonic() - t0:.1f} s")
    print("Criterio: ≥ 8/10 geocodificadas, error Haversine < 0,5 %, sin 429 →",
          "CUMPLE" if encontradas >= 8 and max_pct < 0.5 and n429 == 0 and clasif_ok
          else "NO CUMPLE")


if __name__ == "__main__":
    main()
