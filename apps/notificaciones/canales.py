"""Canales de notificación intercambiables (diseño validado en el spike, SP-03).

La lógica de negocio solo conoce CanalNotificacion; cada proveedor es una implementación.
"""
from __future__ import annotations

import smtplib
from abc import ABC, abstractmethod
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core import mail

from .models import EnvioNotificacion

TIMEOUT_SEGUNDOS = 15
Estado = EnvioNotificacion.Estado


@dataclass
class ResultadoEnvio:
    ok: bool
    estado: str
    id_externo: str = ""
    error: str = ""


def _fallido(error: str) -> ResultadoEnvio:
    return ResultadoEnvio(False, Estado.FALLIDO, error=error[:255])


class CanalNotificacion(ABC):
    @abstractmethod
    def enviar(self, destino: str, mensaje: str) -> ResultadoEnvio: ...

    def consultar_estado(self, id_externo: str) -> str | None:
        """Estado de entrega según el proveedor; None si no se sabe o no lo informa."""
        return None


class WhatsAppEvolution(CanalNotificacion):
    """Evolution API v2 (integración no oficial, solo para el piloto; decisión DT-02)."""

    ESTADOS = {"PENDING": Estado.EN_COLA, "SERVER_ACK": Estado.ENVIADO,
               "DELIVERY_ACK": Estado.ENTREGADO, "READ": Estado.LEIDO, "PLAYED": Estado.LEIDO,
               "ERROR": Estado.FALLIDO}

    def __init__(self, url_base: str, api_key: str, instancia: str):
        self.url_base = url_base.rstrip("/")
        self.instancia = instancia
        self.cabeceras = {"apikey": api_key, "Content-Type": "application/json"}

    def enviar(self, destino: str, mensaje: str) -> ResultadoEnvio:
        try:
            r = requests.post(f"{self.url_base}/message/sendText/{self.instancia}",
                              json={"number": destino.lstrip("+"), "text": mensaje},
                              headers=self.cabeceras, timeout=TIMEOUT_SEGUNDOS)
            if r.status_code >= 400:
                return _fallido(f"HTTP {r.status_code}")
            datos = r.json() if r.content else {}
            return ResultadoEnvio(True, Estado.ENVIADO, (datos.get("key") or {}).get("id") or "")
        except (requests.RequestException, ValueError) as e:
            return _fallido(type(e).__name__)

    # Del más avanzado al menos: un mensaje leído también fue entregado
    PRIORIDAD = ("READ", "PLAYED", "DELIVERY_ACK", "SERVER_ACK", "PENDING", "ERROR")

    def consultar_estado(self, id_externo: str) -> str | None:
        # findStatusMessage ignora el filtro por keyId y devuelve los estados de otros mensajes,
        # así que se lee el historial de estados (MessageUpdate) del propio mensaje.
        try:
            r = requests.post(f"{self.url_base}/chat/findMessages/{self.instancia}",
                              json={"where": {"key": {"id": id_externo}}},
                              headers=self.cabeceras, timeout=TIMEOUT_SEGUNDOS)
            datos = r.json()
            registros = (datos.get("messages") or {}).get("records", []) if isinstance(datos, dict) else []
            registros = [m for m in registros if (m.get("key") or {}).get("id") == id_externo]
            if not registros:
                return None
            vistos = {u.get("status") for u in registros[0].get("MessageUpdate") or []}
            return next((self.ESTADOS[s] for s in self.PRIORIDAD if s in vistos), None)
        except (requests.RequestException, ValueError, AttributeError):
            return None


class SmsGatewayAndroid(CanalNotificacion):
    """SMS Gateway for Android en modo servidor local (decisión DT-03)."""

    ESTADOS = {"Pending": Estado.EN_COLA, "Processed": Estado.EN_COLA, "Sent": Estado.ENVIADO,
               "Delivered": Estado.ENTREGADO, "Failed": Estado.FALLIDO}

    def __init__(self, url_base: str, usuario: str, clave: str):
        self.url_base = url_base.rstrip("/")
        self.auth = (usuario, clave)

    def enviar(self, destino: str, mensaje: str) -> ResultadoEnvio:
        try:
            r = requests.post(f"{self.url_base}/message",
                              json={"message": mensaje, "phoneNumbers": [destino]},
                              auth=self.auth, timeout=TIMEOUT_SEGUNDOS)
            if r.status_code >= 400:
                return _fallido(f"HTTP {r.status_code}")
            datos = r.json() if r.content else {}
            return ResultadoEnvio(True, Estado.EN_COLA, datos.get("id") or "")
        except (requests.RequestException, ValueError) as e:
            return _fallido(type(e).__name__)

    def consultar_estado(self, id_externo: str) -> str | None:
        try:
            r = requests.get(f"{self.url_base}/message/{id_externo}", auth=self.auth,
                             timeout=TIMEOUT_SEGUNDOS)
            return self.ESTADOS.get(r.json().get("state"))
        except (requests.RequestException, ValueError, AttributeError):
            return None


class CorreoSMTP(CanalNotificacion):
    """Correo con la configuración EMAIL_* de Django (Mailpit en desarrollo)."""

    def enviar(self, destino: str, mensaje: str) -> ResultadoEnvio:
        correo = mail.EmailMessage("SVR: control de cumplimiento pendiente", mensaje,
                                   settings.DEFAULT_FROM_EMAIL, [destino],
                                   connection=mail.get_connection(timeout=TIMEOUT_SEGUNDOS))
        try:
            correo.send()
        except (OSError, smtplib.SMTPException) as e:
            return _fallido(type(e).__name__)
        # SMTP no informa la entrega final: «ENVIADO» = aceptado por el servidor de correo
        return ResultadoEnvio(True, Estado.ENVIADO)


def obtener(canal: str) -> CanalNotificacion | None:
    """El canal configurado en .env, o None si falta su configuración."""
    if canal == EnvioNotificacion.Canal.WHATSAPP and settings.WHATSAPP_URL:
        return WhatsAppEvolution(settings.WHATSAPP_URL, settings.WHATSAPP_API_KEY,
                                 settings.WHATSAPP_INSTANCIA)
    if canal == EnvioNotificacion.Canal.SMS and settings.SMS_URL:
        return SmsGatewayAndroid(settings.SMS_URL, settings.SMS_USUARIO, settings.SMS_CLAVE)
    if canal == EnvioNotificacion.Canal.CORREO:
        return CorreoSMTP()
    return None
