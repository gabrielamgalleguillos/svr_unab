"""Spike 3: envío por WhatsApp (Evolution API), SMS (SMS Gateway for Android) y correo (Mailpit).

Uso:
  python 03_mensajeria.py qr          # crea la instancia de Evolution y guarda el QR en resultados/qr.png
  python 03_mensajeria.py enviar      # envía un mensaje por cada canal y consulta el estado
  python 03_mensajeria.py respaldo    # prueba la cadena WhatsApp → SMS → correo

Configuración: copiar .env.example a .env y completar (el .env no se sube al repositorio).
"""
from __future__ import annotations

import base64
import os
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

from canales import (CorreoSMTP, SmsGatewayAndroid, WhatsAppEvolution,
                     enviar_con_respaldo)

BASE = Path(__file__).parent
RESULTADOS = BASE / "resultados"
load_dotenv(BASE / ".env")

MENSAJE = ("SVR (prueba del spike): este es un mensaje de prueba. "
           "Enlace de ejemplo: https://localhost:8000/verificar/TOKEN-DE-PRUEBA")


def env(nombre: str, defecto: str | None = None) -> str:
    valor = os.getenv(nombre, defecto)
    if valor is None:
        sys.exit(f"Falta la variable {nombre} en spike/.env")
    return valor


def canal_whatsapp() -> WhatsAppEvolution:
    return WhatsAppEvolution(env("EVOLUTION_URL", "http://localhost:8080"),
                             env("EVOLUTION_API_KEY"), env("EVOLUTION_INSTANCIA", "svr-spike"))


def canal_sms() -> SmsGatewayAndroid:
    return SmsGatewayAndroid(env("SMSGW_URL"), env("SMSGW_USUARIO"), env("SMSGW_CLAVE"))


def canal_correo() -> CorreoSMTP:
    return CorreoSMTP(env("SMTP_HOST", "localhost"), int(env("SMTP_PUERTO", "1025")),
                      env("SMTP_REMITENTE", "svr@localhost"))


def crear_qr() -> None:
    url, clave, instancia = (env("EVOLUTION_URL", "http://localhost:8080"),
                             env("EVOLUTION_API_KEY"), env("EVOLUTION_INSTANCIA", "svr-spike"))
    h = {"apikey": clave}
    r = requests.post(f"{url}/instance/create", headers=h, timeout=30, json={
        "instanceName": instancia, "qrcode": True, "integration": "WHATSAPP-BAILEYS"})
    print("instance/create →", r.status_code)
    r = requests.get(f"{url}/instance/connect/{instancia}", headers=h, timeout=30)
    datos = r.json()
    qr = datos.get("base64") or (datos.get("qrcode") or {}).get("base64")
    if not qr:
        print("No llegó QR (¿ya está vinculada?). Respuesta:", datos)
        return
    RESULTADOS.mkdir(exist_ok=True)
    (RESULTADOS / "qr.png").write_bytes(base64.b64decode(qr.split(",", 1)[-1]))
    print("QR guardado en", RESULTADOS / "qr.png",
          "→ escanéalo con WhatsApp > Dispositivos vinculados (número secundario).")


def enviar_todos() -> None:
    pruebas = [
        (canal_whatsapp(), env("DESTINO_TELEFONO")),
        (canal_sms(), env("DESTINO_TELEFONO")),
        (canal_correo(), env("DESTINO_CORREO", "prueba@svr.local")),
    ]
    for canal, destino in pruebas:
        t0 = time.perf_counter()
        r = canal.enviar(destino, MENSAJE)
        ms = (time.perf_counter() - t0) * 1000
        print(f"[{canal.nombre:8}] ok={r.ok} estado={r.estado} id={r.id_externo} "
              f"{ms:.0f} ms" + (f" error={r.error}" if r.error else ""))
        if r.ok and r.id_externo:
            for _ in range(6):  # hasta 30 s esperando el acuse de entrega
                time.sleep(5)
                estado = canal.consultar_estado(r.id_externo)
                if estado:
                    print(f"           estado reportado por el proveedor: {estado}")
                if estado and estado.upper() in ("DELIVERED", "DELIVERY_ACK", "READ", "FAILED"):
                    break
            else:
                if canal.nombre == "CORREO":
                    print("           (SMTP no informa entrega; revisar http://localhost:8025)")


def probar_respaldo() -> None:
    """WhatsApp con una instancia inexistente para forzar el paso a SMS y luego a correo."""
    whatsapp_caido = WhatsAppEvolution(env("EVOLUTION_URL", "http://localhost:8080"),
                                       env("EVOLUTION_API_KEY"), "instancia-inexistente")
    resultados = enviar_con_respaldo([
        (whatsapp_caido, env("DESTINO_TELEFONO")),
        (canal_sms(), env("DESTINO_TELEFONO")),
        (canal_correo(), env("DESTINO_CORREO", "prueba@svr.local")),
    ], MENSAJE)
    for i, r in enumerate(resultados, 1):
        print(f"intento {i}: {r.canal:8} ok={r.ok} estado={r.estado}"
              + (f" error={r.error}" if r.error else ""))


if __name__ == "__main__":
    acciones = {"qr": crear_qr, "enviar": enviar_todos, "respaldo": probar_respaldo}
    accion = sys.argv[1] if len(sys.argv) > 1 else ""
    if accion not in acciones:
        sys.exit(__doc__)
    acciones[accion]()
