"""Reglas del enrolamiento (OE1, flujo 1).

- 1 reintento inmediato; tras 2 comparaciones fallidas el caso pasa a revisión manual.
- La persona nunca ve el puntaje: solo «procesando», «intente nuevamente» o «recibido».
"""
import hashlib
import logging

from django.conf import settings
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from apps.core import auditoria, cifrado
from apps.core.middleware import ip_cliente
from apps.core.models import Consentimiento
from apps.personas.models import PersonaControlada
from apps.verificacion import tokens
from apps.verificacion.models import InstanciaControl

from . import servicio
from .models import Comparacion, Enrolamiento, ImagenCifrada

logger = logging.getLogger(__name__)

PLANTILLA_CONSENTIMIENTO = "biometria/consentimiento_texto.html"


def texto_consentimiento() -> str:
    return render_to_string(PLANTILLA_CONSENTIMIENTO,
                            {"version": settings.CONSENTIMIENTO_VERSION,
                             "contacto": settings.CONSENTIMIENTO_CONTACTO})


@transaction.atomic
def iniciar(request, token) -> Enrolamiento:
    """Registra el consentimiento y abre el enrolamiento (el tiempo de OE1 se mide desde aquí)."""
    persona = token.instancia.persona
    existente = Enrolamiento.objects.filter(instancia=token.instancia).first()
    if existente:
        return existente
    texto = texto_consentimiento()
    Consentimiento.objects.create(
        persona=persona, version_texto=settings.CONSENTIMIENTO_VERSION,
        hash_texto=hashlib.sha256(texto.encode()).hexdigest(), ip=ip_cliente(request),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:400])
    _estado_instancia(token.instancia, InstanciaControl.Estado.EN_CURSO)
    return Enrolamiento.objects.create(persona=persona, instancia=token.instancia,
                                       vigente=False)


def recibir_fotos(enrolamiento: Enrolamiento, cedula: bytes, selfie: bytes) -> None:
    """Normaliza y cifra las imágenes (frente de la cédula y selfie) y encola la comparación."""
    imagenes = [
        (ImagenCifrada.Tipo.CEDULA,
         servicio.preparar(cedula, settings.BIOMETRIA_MAX_LADO_CEDULA_PX)),
        (ImagenCifrada.Tipo.SELFIE_ENROLAMIENTO, servicio.preparar(selfie)),
    ]
    with transaction.atomic():
        for tipo, datos in imagenes:
            archivo = cifrado.guardar_cifrado(datos, f"enrolamiento/{enrolamiento.persona_id}")
            ImagenCifrada.objects.create(tipo=tipo, ruta_archivo=archivo.ruta_relativa,
                                         sha256=archivo.sha256,
                                         tamano_bytes=archivo.tamano_bytes,
                                         enrolamiento=enrolamiento)
        enrolamiento.procesando = True
        enrolamiento.save(update_fields=["procesando"])
    encolar(enrolamiento)


def encolar(enrolamiento: Enrolamiento) -> None:
    from django_q.tasks import async_task
    async_task("apps.biometria.enrolamiento.procesar", enrolamiento.pk,
               task_name=f"enrolamiento-{enrolamiento.pk}-{enrolamiento.intentos + 1}")


def _ultima(enrolamiento, tipo) -> ImagenCifrada:
    return enrolamiento.imagenes.filter(tipo=tipo).latest("creado_en")


def procesar(enrolamiento_id: int) -> None:
    """Tarea de django-q2: compara la cédula con la selfie y decide el estado."""
    enrolamiento = Enrolamiento.objects.select_related("persona", "instancia").get(
        pk=enrolamiento_id)
    if not enrolamiento.procesando:
        return
    cedula = _ultima(enrolamiento, ImagenCifrada.Tipo.CEDULA)
    selfie = _ultima(enrolamiento, ImagenCifrada.Tipo.SELFIE_ENROLAMIENTO)
    try:
        r = servicio.comparar(cifrado.leer_cifrado(cedula.ruta_archivo, cedula.sha256),
                              cifrado.leer_cifrado(selfie.ruta_archivo, selfie.sha256))
    except Exception:
        logger.exception("Falló la comparación del enrolamiento %s", enrolamiento_id)
        r = servicio.Resultado(False, None, settings.BIOMETRIA_UMBRAL, None, None, 0, "",
                               error="Error interno al comparar.")
    Comparacion.objects.create(
        imagen_referencia=cedula, imagen_sonda=selfie, modelo=settings.BIOMETRIA_MODELO,
        detector=f"{r.detector_cedula or '-'}/{settings.BIOMETRIA_DETECTOR}",  # cédula/selfie
        metrica_distancia=settings.BIOMETRIA_METRICA,
        distancia=r.distancia, umbral=r.umbral, coincide=r.coincide,
        antispoofing_real=r.antispoofing_real, antispoofing_puntaje=r.antispoofing_puntaje,
        duracion_ms=r.duracion_ms, version_deepface=r.version_deepface, error=r.error)
    _decidir(enrolamiento, r)


@transaction.atomic
def _decidir(enrolamiento: Enrolamiento, r: servicio.Resultado) -> None:
    persona = enrolamiento.persona
    enrolamiento.procesando = False
    if r.coincide:
        _finalizar(enrolamiento, Enrolamiento.Estado.APROBADO)
        Enrolamiento.objects.filter(persona=persona).exclude(pk=enrolamiento.pk).update(
            vigente=False)
        enrolamiento.vigente = True
        persona.estado = PersonaControlada.Estado.ACTIVA
    else:
        enrolamiento.intentos += 1
        if enrolamiento.intentos >= settings.BIOMETRIA_MAX_INTENTOS:
            _finalizar(enrolamiento, Enrolamiento.Estado.REVISION_MANUAL)
            enrolamiento.motivo_revision = r.error or "La selfie no coincide con la cédula."
            persona.estado = PersonaControlada.Estado.REVISION_MANUAL
    enrolamiento.save()
    persona.save(update_fields=["estado", "actualizado_en"])


def _finalizar(enrolamiento: Enrolamiento, estado: str) -> None:
    enrolamiento.estado = estado
    enrolamiento.finalizado_en = timezone.now()
    enrolamiento.duracion_segundos = int(
        (enrolamiento.finalizado_en - enrolamiento.iniciado_en).total_seconds())
    tokens.marcar_usado(enrolamiento.instancia.tokens.latest("creado_en"))
    _estado_instancia(enrolamiento.instancia, InstanciaControl.Estado.COMPLETADA)


def _estado_instancia(instancia, estado: str) -> None:
    """La instancia de tipo enrolamiento sigue al enrolamiento: en curso y luego completada."""
    instancia.estado = estado
    instancia.save(update_fields=["estado"])


def estado_publico(enrolamiento: Enrolamiento) -> str:
    """Lo único que ve la persona; nunca el puntaje ni el motivo."""
    if enrolamiento.procesando:
        return "PROCESANDO"
    if enrolamiento.estado in (Enrolamiento.Estado.APROBADO, Enrolamiento.Estado.REVISION_MANUAL):
        return "LISTO"
    if enrolamiento.intentos > 0:
        return "REINTENTAR"
    return "EN_CURSO"


@transaction.atomic
def resolver_revision(enrolamiento: Enrolamiento, aprobar: bool, motivo: str, usuario,
                      request=None) -> None:
    """Revisión manual (S1-11) por el administrador de casos."""
    persona = enrolamiento.persona
    enrolamiento.revisado_por = usuario
    enrolamiento.motivo_revision = motivo
    if aprobar:
        enrolamiento.estado = Enrolamiento.Estado.APROBADO
        Enrolamiento.objects.filter(persona=persona).exclude(pk=enrolamiento.pk).update(
            vigente=False)
        enrolamiento.vigente = True
        persona.estado = PersonaControlada.Estado.ACTIVA
    else:
        enrolamiento.estado = Enrolamiento.Estado.RECHAZADO
        persona.estado = PersonaControlada.Estado.PENDIENTE_ENROLAMIENTO
    enrolamiento.save()
    persona.save(update_fields=["estado", "actualizado_en"])
    auditoria.registrar(usuario, "revision_enrolamiento", enrolamiento,
                        {"aprobado": aprobar, "motivo": motivo}, request)
