"""Tareas en segundo plano de django-q2 (S2-01, S2-06, S2-07 y S2-09).

`revisar` corre cada minuto (ver el comando programar_tareas). Los envíos se encolan solo
con el id de la instancia: el token se genera dentro de `notificar`, así su valor en claro
nunca queda guardado en la base de datos, ni siquiera en la cola.
"""
import logging
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.notificaciones import servicios as notificaciones
from apps.notificaciones.models import EnvioNotificacion
from apps.personas.models import PersonaControlada
from apps.priorizacion import reglas

from . import servicios, tokens
from .models import InstanciaControl, IntentoVerificacion, Token

logger = logging.getLogger(__name__)
GRACIA_PROCESANDO = timedelta(minutes=10)


def encolar_notificacion(instancia: InstanciaControl) -> None:
    from django_q.tasks import async_task
    async_task("apps.verificacion.tareas.notificar", instancia.pk,
               task_name=f"notificar-{instancia.pk}")


def _mensaje(instancia, token, valor) -> str:
    url = settings.SITIO_URL.rstrip("/") + reverse("verificacion:verificar", args=[valor])
    nombre = instancia.persona.nombres.split()[0].title()
    hora = timezone.localtime(token.expira_en).strftime("%H:%M")
    return (f"Hola, {nombre}. Tiene un control de cumplimiento pendiente.\n"
            f"Ingrese antes de las {hora} desde su domicilio:\n{url}\n"
            "El enlace es personal y sirve una sola vez.")


def notificar(instancia_id: int) -> None:
    """Emite un token nuevo (anula el anterior) y lo envía por la cadena de canales."""
    instancia = InstanciaControl.objects.select_related("persona").get(pk=instancia_id)
    if (instancia.estado not in servicios.ABIERTAS or instancia.ventana_fin <= timezone.now()
            or instancia.persona.estado == PersonaControlada.Estado.BAJA):
        return
    token, valor = tokens.reemplazar(instancia)
    if not notificaciones.enviar_enlace(instancia, token, _mensaje(instancia, token, valor)):
        logger.warning("Ningún canal aceptó el envío de la instancia %s", instancia_id)


def _inicio_de_horario(persona, ahora: datetime) -> datetime | None:
    """Inicio del horario de control en curso, o None si ahora está fuera de él.
    Los horarios de reclusión nocturna cruzan la medianoche."""
    inicio, fin, hora = persona.hora_inicio_control, persona.hora_fin_control, ahora.time()
    if inicio <= fin:
        dentro, dia = inicio <= hora < fin, ahora.date()
    elif hora >= inicio:
        dentro, dia = True, ahora.date()
    else:
        dentro, dia = hora < fin, ahora.date() - timedelta(days=1)
    if not dentro:
        return None
    return timezone.make_aware(datetime.combine(dia, inicio))


def programar_diarias() -> int:
    """Crea el control diario de cada persona al comenzar su horario (S2-01)."""
    ahora, creadas = timezone.localtime(), 0
    for pk in servicios.elegibles().values_list("pk", flat=True):
        with transaction.atomic():
            persona = PersonaControlada.objects.select_for_update().get(pk=pk)
            desde = _inicio_de_horario(persona, ahora)
            if desde is None or persona.instancias.filter(
                    tipo=InstanciaControl.Tipo.DIARIA, ventana_inicio__gte=desde).exists():
                continue
            instancia = servicios.crear_instancia(persona, InstanciaControl.Tipo.DIARIA)
        encolar_notificacion(instancia)
        creadas += 1
    return creadas


def _abiertas():
    return (InstanciaControl.objects.filter(estado__in=servicios.ABIERTAS)
            .exclude(tipo=InstanciaControl.Tipo.ENROLAMIENTO))


def actualizar_estados() -> None:
    """Consulta a los proveedores si los mensajes en tránsito ya se entregaron."""
    envios = EnvioNotificacion.objects.filter(
        instancia__in=_abiertas(), estado__in=notificaciones.EN_TRANSITO).exclude(
        canal=EnvioNotificacion.Canal.CORREO).exclude(id_externo="")
    for envio in envios:
        notificaciones.actualizar_estado(envio)


def reenviar_pendientes() -> int:
    """Dentro de la ventana, vuelve a enviar si el enlace expiró sin uso o si todos los canales
    fallaron (S2-06 y S2-09)."""
    ahora, reenvios = timezone.now(), 0
    espera = timedelta(minutes=settings.NOTIFICACION_REINTENTO_MINUTOS)
    for instancia in _abiertas().filter(ventana_fin__gt=ahora):
        if IntentoVerificacion.objects.filter(token__instancia=instancia, procesando=True).exists():
            continue
        token = instancia.tokens.order_by("-creado_en", "-pk").first()
        expirado = token is not None and (token.estado == Token.Estado.EXPIRADO
                                          or token.expira_en <= ahora)
        ultimo = instancia.envios.order_by("-actualizado_en").first()
        referencia = ultimo.actualizado_en if ultimo else instancia.creado_en
        sin_entrega = (referencia <= ahora - espera and not instancia.envios.exclude(
            estado=EnvioNotificacion.Estado.FALLIDO).exists())
        en_uso = token is not None and token.intentos.exists()
        if expirado or (sin_entrega and not en_uso):
            encolar_notificacion(instancia)
            reenvios += 1
    return reenvios


def cerrar_vencidas() -> int:
    """Al vencer la ventana sin verificación completa: instancia expirada y ALERTA_TIEMPO."""
    ahora, cerradas = timezone.now(), 0
    for instancia in _abiertas().filter(ventana_fin__lte=ahora).select_related("persona"):
        procesando = IntentoVerificacion.objects.filter(token__instancia=instancia, procesando=True)
        if instancia.ventana_fin > ahora - GRACIA_PROCESANDO and procesando.exists():
            continue  # la comparación facial aún puede terminar
        with transaction.atomic():
            instancia.estado = InstanciaControl.Estado.EXPIRADA
            instancia.save(update_fields=["estado"])
            instancia.tokens.filter(estado=Token.Estado.ACTIVO).update(
                estado=Token.Estado.EXPIRADO)
            procesando.update(procesando=False)
            if instancia.persona.estado != PersonaControlada.Estado.BAJA:
                reglas.clasificar(instancia)  # R-TMP-01, salvo que haya una alerta de seguridad
        cerradas += 1
    return cerradas


def cerrar_enrolamientos_vencidos() -> int:
    """Un enlace de enrolamiento que vence sin terminarse deja su instancia expirada.
    No se clasifica: el enrolamiento no es un control de cumplimiento."""
    from apps.biometria.models import Enrolamiento

    vencidas = (InstanciaControl.objects
                .filter(tipo=InstanciaControl.Tipo.ENROLAMIENTO, estado__in=servicios.ABIERTAS,
                        ventana_fin__lte=timezone.now())
                .exclude(enrolamientos__procesando=True))
    cerradas = 0
    for instancia in vencidas:
        with transaction.atomic():
            instancia.estado = InstanciaControl.Estado.EXPIRADA
            instancia.save(update_fields=["estado"])
            instancia.tokens.filter(estado=Token.Estado.ACTIVO).update(
                estado=Token.Estado.EXPIRADO)
        cerradas += 1
    return cerradas


def revisar() -> None:
    """Ejecución de cada minuto."""
    programar_diarias()
    actualizar_estados()
    reenviar_pendientes()
    cerrar_vencidas()
    cerrar_enrolamientos_vencidos()
