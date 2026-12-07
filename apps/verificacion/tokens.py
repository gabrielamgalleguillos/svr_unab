"""Enlaces de un solo uso (riesgo R11).

El valor del token solo existe en el enlace que recibe la persona; en la base de
datos se guarda su hash SHA-256, así una filtración de la BD no expone enlaces válidos.
"""
import hashlib
import secrets
from datetime import timedelta
from enum import Enum

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.middleware import ip_cliente
from apps.core.run import limpiar_run, validar_run

from .models import EventoSeguridad, InstanciaControl, Token


def hash_token(valor: str) -> str:
    return hashlib.sha256(valor.encode()).hexdigest()


@transaction.atomic
def emitir(persona, tipo: str, horas: float, solicitado_por=None) -> tuple[Token, str]:
    """Crea la instancia de control y su token. Devuelve (token, valor_en_claro)."""
    ahora = timezone.now()
    instancia = InstanciaControl.objects.create(
        persona=persona, tipo=tipo, ventana_inicio=ahora,
        ventana_fin=ahora + timedelta(hours=horas), solicitada_por=solicitado_por)
    valor = secrets.token_urlsafe(32)
    token = Token.objects.create(instancia=instancia, token_hash=hash_token(valor),
                                 expira_en=ahora + timedelta(hours=horas))
    return token, valor


@transaction.atomic
def reemplazar(instancia: InstanciaControl) -> tuple[Token, str]:
    """Emite un token nuevo para la instancia y anula el anterior (S2-06 y S2-09).
    Vale hasta completar las 2 horas; pasado ese plazo, hasta el fin de la tolerancia."""
    ahora = timezone.now()
    anterior = instancia.tokens.order_by("-creado_en", "-pk").first()
    instancia.tokens.filter(estado=Token.Estado.ACTIVO).update(estado=Token.Estado.EXPIRADO)
    plazo = instancia.ventana_inicio + timedelta(hours=settings.TOKEN_HORAS_EXPIRACION)
    valor = secrets.token_urlsafe(32)
    token = Token.objects.create(instancia=instancia, token_hash=hash_token(valor),
                                 expira_en=plazo if ahora < plazo else instancia.ventana_fin,
                                 reemplaza_a=anterior)
    return token, valor


def anular_activos(persona, tipo: str) -> int:
    """Al emitir un enlace nuevo, los anteriores del mismo tipo dejan de servir y sus
    instancias abiertas quedan expiradas (no quedan «pendientes» para siempre)."""
    InstanciaControl.objects.filter(
        persona=persona, tipo=tipo,
        estado__in=[InstanciaControl.Estado.PENDIENTE, InstanciaControl.Estado.EN_CURSO],
    ).update(estado=InstanciaControl.Estado.EXPIRADA)
    return Token.objects.filter(instancia__persona=persona, instancia__tipo=tipo,
                                estado=Token.Estado.ACTIVO).update(estado=Token.Estado.EXPIRADO)


class Estado(Enum):
    VALIDO = "valido"
    INEXISTENTE = "inexistente"
    EXPIRADO = "expirado"
    USADO = "usado"
    BLOQUEADO = "bloqueado"


def _evento(request, tipo, token=None, **detalle):
    EventoSeguridad.objects.create(
        token=token, tipo=tipo, ip=ip_cliente(request),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:400], detalle=detalle)


def buscar(valor: str) -> Token | None:
    """Busca el token sin validarlo ni registrar eventos."""
    return (Token.objects.select_related("instancia__persona")
            .filter(token_hash=hash_token(valor)).first())


def resolver(request, valor: str) -> tuple[Estado, Token | None]:
    """Busca el token del enlace y verifica que se pueda usar."""
    token = buscar(valor)
    if token is None:
        _evento(request, EventoSeguridad.Tipo.TOKEN_INEXISTENTE)
        return Estado.INEXISTENTE, None
    request.svr_token = token  # para el registro de accesos
    ahora = timezone.now()
    if token.estado == Token.Estado.USADO:
        _evento(request, EventoSeguridad.Tipo.REUSO_TOKEN, token)  # alerta de seguridad (R11)
        return Estado.USADO, token
    if token.estado == Token.Estado.EXPIRADO or token.expira_en <= ahora:
        if token.estado != Token.Estado.EXPIRADO:
            token.estado = Token.Estado.EXPIRADO
            token.save(update_fields=["estado"])
        return Estado.EXPIRADO, token
    if token.bloqueado_hasta and token.bloqueado_hasta > ahora:
        return Estado.BLOQUEADO, token
    return Estado.VALIDO, token


# Un RUN mal escrito (dígito verificador incorrecto) se rechaza sin gastar un intento: no puede ser
# el de nadie, así que no sirve para adivinar, y un error de tipeo no debe bloquear el enlace (QA-04).
RUN_MAL_ESCRITO = "El RUN no es válido: revise los números y el dígito verificador."


def run_bien_escrito(run_ingresado: str) -> bool:
    return validar_run(run_ingresado)


def mensaje_run_incorrecto(restantes: int) -> str:
    if restantes == 1:
        return "El RUN no coincide. Le queda 1 intento."
    return f"El RUN no coincide. Le quedan {restantes} intentos."


def verificar_run(request, token: Token, run_ingresado: str) -> tuple[bool, int]:
    """Compara el RUN con el de la persona. Tras 3 fallos bloquea el enlace 15 minutos.
    Devuelve (correcto, intentos_restantes)."""
    if limpiar_run(run_ingresado) == limpiar_run(token.instancia.persona.run):
        if token.intentos_run:
            token.intentos_run = 0
            token.save(update_fields=["intentos_run"])
        return True, settings.RUN_MAX_INTENTOS
    token.intentos_run += 1
    restantes = settings.RUN_MAX_INTENTOS - token.intentos_run
    if restantes <= 0:
        token.bloqueado_hasta = timezone.now() + timedelta(minutes=settings.RUN_MINUTOS_BLOQUEO)
        token.intentos_run = 0
        _evento(request, EventoSeguridad.Tipo.RUN_BLOQUEO, token)
    token.save(update_fields=["intentos_run", "bloqueado_hasta"])
    return False, max(restantes, 0)


def marcar_usado(token: Token) -> None:
    token.estado = Token.Estado.USADO
    token.usado_en = timezone.now()
    token.save(update_fields=["estado", "usado_en"])
