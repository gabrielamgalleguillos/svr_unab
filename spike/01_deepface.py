"""Spike 1: verificación facial 1:1 con DeepFace y anti-spoofing.

Uso:  python 01_deepface.py
Entradas (en spike/datos/, fuera del repositorio):
  pares.csv           imagen_a,imagen_b,misma_persona,caso
                      misma_persona = 1/0; caso = selfie-selfie | selfie-cedula
  antispoofing.csv    imagen,real          real = 1 (selfie viva) / 0 (foto de pantalla o impresa)
Salidas: resultados/deepface_pares.csv, resultados/deepface_antispoofing.csv, resumen en consola.

Solo usar imágenes propias, ficticias o de datasets públicos (Ley 21.719).
"""
from __future__ import annotations

import csv
import time
from pathlib import Path

import psutil
from deepface import DeepFace

BASE = Path(__file__).parent
DATOS = BASE / "datos"
RESULTADOS = BASE / "resultados"

MODELOS = ["Facenet512", "ArcFace"]
DETECTORES = ["retinaface", "opencv"]
METRICA = "cosine"


def leer_csv(nombre: str) -> list[dict]:
    ruta = DATOS / nombre
    if not ruta.exists():
        print(f"  (no existe {ruta}; se omite)")
        return []
    with open(ruta, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def ram_mb() -> float:
    return psutil.Process().memory_info().rss / 1_048_576


def probar_pares(pares: list[dict]) -> list[dict]:
    filas = []
    for modelo in MODELOS:
        for detector in DETECTORES:
            print(f"\n== {modelo} + {detector} ==")
            for i, p in enumerate(pares):
                t0 = time.perf_counter()
                try:
                    r = DeepFace.verify(
                        img1_path=str(DATOS / p["imagen_a"]),
                        img2_path=str(DATOS / p["imagen_b"]),
                        model_name=modelo, detector_backend=detector,
                        distance_metric=METRICA, anti_spoofing=False,
                    )
                    error, verificado = None, r["verified"]
                    distancia, umbral = r["distance"], r["threshold"]
                except ValueError as e:  # rostro no detectado
                    error, verificado, distancia, umbral = str(e)[:120], None, None, None
                ms = (time.perf_counter() - t0) * 1000
                esperado = p["misma_persona"] == "1"
                fila = {
                    "modelo": modelo, "detector": detector, "caso": p["caso"],
                    "imagen_a": p["imagen_a"], "imagen_b": p["imagen_b"],
                    "esperado": esperado, "verificado": verificado,
                    "correcto": verificado == esperado,
                    "distancia": distancia and round(distancia, 4),
                    "umbral": umbral, "ms": round(ms), "en_frio": i == 0,
                    "ram_mb": round(ram_mb()), "error": error,
                }
                filas.append(fila)
                print(f"  {p['caso']:13} esperado={esperado!s:5} obtenido={verificado!s:5} "
                      f"dist={fila['distancia']} umbral={umbral} {fila['ms']} ms"
                      + (f"  ERROR: {error}" if error else ""))
    return filas


def probar_antispoofing(imagenes: list[dict]) -> list[dict]:
    print("\n== Anti-spoofing (extract_faces, solo selfies) ==")
    filas = []
    for im in imagenes:
        t0 = time.perf_counter()
        try:
            caras = DeepFace.extract_faces(img_path=str(DATOS / im["imagen"]),
                                           detector_backend="retinaface", anti_spoofing=True)
            es_real = caras[0]["is_real"]
            puntaje = round(float(caras[0]["antispoof_score"]), 4)
            error = None
        except ValueError as e:
            es_real, puntaje, error = None, None, str(e)[:120]
        esperado = im["real"] == "1"
        filas.append({"imagen": im["imagen"], "esperado_real": esperado, "is_real": es_real,
                      "correcto": es_real == esperado, "puntaje": puntaje,
                      "ms": round((time.perf_counter() - t0) * 1000), "error": error})
        print(f"  {im['imagen']:30} esperado_real={esperado!s:5} is_real={es_real!s:5} "
              f"puntaje={puntaje}" + (f"  ERROR: {error}" if error else ""))
    return filas


def probar_dt10(pares: list[dict]) -> None:
    """DT-10: ¿verify(anti_spoofing=True) rechaza la foto de la cédula?"""
    casos = [p for p in pares if p["caso"] == "selfie-cedula" and p["misma_persona"] == "1"]
    print("\n== DT-10: verify(anti_spoofing=True) con selfie vs. cédula ==")
    for p in casos[:3]:
        try:
            r = DeepFace.verify(str(DATOS / p["imagen_a"]), str(DATOS / p["imagen_b"]),
                                model_name=MODELOS[0], detector_backend="retinaface",
                                anti_spoofing=True)
            print(f"  {p['imagen_b']}: sin rechazo (verified={r['verified']})")
        except ValueError as e:
            print(f"  {p['imagen_b']}: RECHAZADA por anti-spoofing → {str(e)[:100]}")


def guardar(nombre: str, filas: list[dict]) -> None:
    if not filas:
        return
    with open(RESULTADOS / nombre, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=filas[0].keys())
        w.writeheader()
        w.writerows(filas)


def resumir(filas: list[dict], antispoof: list[dict]) -> None:
    print("\n== Resumen ==")
    for modelo in MODELOS:
        for detector in DETECTORES:
            sub = [f for f in filas if f["modelo"] == modelo and f["detector"] == detector]
            if not sub:
                continue
            for caso in ("selfie-selfie", "selfie-cedula"):
                c = [f for f in sub if f["caso"] == caso]
                if c:
                    print(f"  {modelo:10} {detector:10} {caso:13} "
                          f"correctos {sum(f['correcto'] for f in c)}/{len(c)}")
            calientes = [f["ms"] for f in sub if not f["en_frio"] and f["verificado"] is not None]
            if calientes:
                print(f"  {'':21} tiempo en caliente promedio {sum(calientes) / len(calientes):.0f} ms")
    if antispoof:
        ataques = [a for a in antispoof if not a["esperado_real"]]
        print(f"  Anti-spoofing: correctos {sum(a['correcto'] for a in antispoof)}/{len(antispoof)}"
              f", ataques detectados {sum(a['correcto'] for a in ataques)}/{len(ataques)}")
    print(f"  RAM máxima del proceso: {max((f['ram_mb'] for f in filas), default=0)} MB")


def main() -> None:
    RESULTADOS.mkdir(exist_ok=True)
    pares = leer_csv("pares.csv")
    imagenes = leer_csv("antispoofing.csv")
    filas = probar_pares(pares) if pares else []
    antispoof = probar_antispoofing(imagenes) if imagenes else []
    if pares:
        probar_dt10(pares)
    guardar("deepface_pares.csv", filas)
    guardar("deepface_antispoofing.csv", antispoof)
    resumir(filas, antispoof)


if __name__ == "__main__":
    main()
