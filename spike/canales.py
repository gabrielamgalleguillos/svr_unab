"""Interfaz mínima de canales intercambiables para el spike.

Valida el diseño que se usará en apps/notificaciones: la lógica de negocio
solo conoce CanalNotificacion; cada proveedor es una implementación.
"""
from __future__ import annotations

import smtplib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from email.message import EmailMessage

import requests

TIMEOUT_HTTP = 15


@dataclass
class ResultadoEnvio:
    canal: str
    ok: bool
    id_externo: str | None = None
    estado: str = "EN_COLA"  # EN_COLA, ENVIADO, ENTREGADO, FALLIDO
    error: str | None = None
    enviado_en: datetime = field(default_factory=datetime.now)
    respuesta: dict | None = None


class CanalNotificacion(ABC):
    nombre: str = "base"

    @abstractmethod
    def enviar(self, destino: str, mensaje: str) -> ResultadoEnvio: ...

    def consultar_estado(self, id_externo: str) -> str | None:
        """Estado de entrega según el proveedor; None si el canal no lo soporta."""
        return None


class WhatsAppEvolution(CanalNotificacion):
    """Evolution API v2 (Baileys). Integración no oficial, solo para el piloto."""

    nombre = "WHATSAPP"

    def __init__(self, url_base: str, api_key: str, instancia: str):
        self.url_base = url_base.rstrip("/")
        self.instancia = instancia
        self.headers = {"apikey": api_key, "Content-Type": "application/json"}

    def enviar(self, destino: str, mensaje: str) -> ResultadoEnvio:
        numero = destino.lstrip("+")
        try:
            r = requests.post(
                f"{self.url_base}/message/sendText/{self.instancia}",
                json={"number": numero, "text": mensaje},
                headers=self.headers,
                timeout=TIMEOUT_HTTP,
            )
            datos = r.json() if r.content else {}
            if r.status_code >= 400:
                return ResultadoEnvio(self.nombre, False, estado="FALLIDO",
                                      error=f"HTTP {r.status_code}", respuesta=datos)
            id_externo = (datos.get("key") or {}).get("id")
            return ResultadoEnvio(self.nombre, True, id_externo, "ENVIADO", respuesta=datos)
        except requests.RequestException as e:
            return ResultadoEnvio(self.nombre, False, estado="FALLIDO", error=str(e))

    def consultar_estado(self, id_externo: str) -> str | None:
        try:
            r = requests.post(
                f"{self.url_base}/chat/findStatusMessage/{self.instancia}",
                json={"where": {"keyId": id_externo}},
                headers=self.headers,
                timeout=TIMEOUT_HTTP,
            )
            datos = r.json()
            registros = datos if isinstance(datos, list) else datos.get("records", [])
            return registros[0].get("status") if registros else None
        except (requests.RequestException, ValueError, AttributeError):
            return None


class SmsGatewayAndroid(CanalNotificacion):
    """SMS Gateway for Android en modo servidor local (misma red Wi-Fi)."""

    nombre = "SMS"

    def __init__(self, url_base: str, usuario: str, clave: str):
        self.url_base = url_base.rstrip("/")
        self.auth = (usuario, clave)

    def enviar(self, destino: str, mensaje: str) -> ResultadoEnvio:
        try:
            r = requests.post(
                f"{self.url_base}/message",
                json={"message": mensaje, "phoneNumbers": [destino]},
                auth=self.auth,
                timeout=TIMEOUT_HTTP,
            )
            datos = r.json() if r.content else {}
            if r.status_code >= 400:
                return ResultadoEnvio(self.nombre, False, estado="FALLIDO",
                                      error=f"HTTP {r.status_code}", respuesta=datos)
            return ResultadoEnvio(self.nombre, True, datos.get("id"), "EN_COLA", respuesta=datos)
        except requests.RequestException as e:
            return ResultadoEnvio(self.nombre, False, estado="FALLIDO", error=str(e))

    def consultar_estado(self, id_externo: str) -> str | None:
        try:
            r = requests.get(f"{self.url_base}/message/{id_externo}", auth=self.auth,
                             timeout=TIMEOUT_HTTP)
            return r.json().get("state")
        except (requests.RequestException, ValueError):
            return None


class CorreoSMTP(CanalNotificacion):
    """SMTP genérico. En desarrollo apunta a Mailpit (localhost:1025)."""

    nombre = "CORREO"

    def __init__(self, host: str, puerto: int, remitente: str,
                 usuario: str = "", clave: str = "", usar_tls: bool = False):
        self.host, self.puerto, self.remitente = host, puerto, remitente
        self.usuario, self.clave, self.usar_tls = usuario, clave, usar_tls

    def enviar(self, destino: str, mensaje: str) -> ResultadoEnvio:
        correo = EmailMessage()
        correo["Subject"] = "SVR: verificación pendiente"
        correo["From"] = self.remitente
        correo["To"] = destino
        correo.set_content(mensaje)
        try:
            with smtplib.SMTP(self.host, self.puerto, timeout=TIMEOUT_HTTP) as smtp:
                if self.usar_tls:
                    smtp.starttls()
                if self.usuario:
                    smtp.login(self.usuario, self.clave)
                smtp.send_message(correo)
            # SMTP no informa entrega final: «ENVIADO» = aceptado por el servidor.
            return ResultadoEnvio(self.nombre, True, correo["Message-ID"], "ENVIADO")
        except (OSError, smtplib.SMTPException) as e:
            return ResultadoEnvio(self.nombre, False, estado="FALLIDO", error=str(e))


def enviar_con_respaldo(canales: list[tuple[CanalNotificacion, str]],
                        mensaje: str) -> list[ResultadoEnvio]:
    """Prueba los canales en orden (WhatsApp → SMS → correo) hasta el primer éxito."""
    resultados = []
    for canal, destino in canales:
        resultado = canal.enviar(destino, mensaje)
        resultados.append(resultado)
        if resultado.ok:
            break
    return resultados
