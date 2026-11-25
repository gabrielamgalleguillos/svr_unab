"""Verificación facial del control (S2-04): 1 reintento; tras 2 fallos, revisión manual.

La persona nunca ve el puntaje ni la distancia: solo «procesando», «tome otra foto» o
«Proceso completado».
"""
import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.biometria import servicio
from apps.biometria.models import Comparacion, Enrolamiento, ImagenCifrada
from apps.core import cifrado

from . import tokens
from .models import InstanciaControl, IntentoVerificacion

logger = logging.getLogger(__name__)


def recibir_selfie(intento: IntentoVerificacion, datos: bytes) -> None:
    """Normaliza y cifra la selfie, y encola la comparación."""
    jpeg = servicio.preparar(datos)
    persona_id = intento.token.instancia.persona_id
    archivo = cifrado.guardar_cifrado(jpeg, f"verificacion/{persona_id}")
    with transaction.atomic():
        ImagenCifrada.objects.create(tipo=ImagenCifrada.Tipo.SELFIE_VERIFICACION,
                                     ruta_archivo=archivo.ruta_relativa, sha256=archivo.sha256,
                                     tamano_bytes=archivo.tamano_bytes, intento=intento)
        intento.procesando = True
        intento.save(update_fields=["procesando"])
    encolar(intento)


def encolar(intento: IntentoVerificacion) -> None:
    from django_q.tasks import async_task
    async_task("apps.verificacion.flujo.procesar", intento.pk,
               task_name=f"verificacion-{intento.pk}-{intento.intentos_faciales + 1}")


def _referencia(persona) -> ImagenCifrada | None:
    """Selfie del enrolamiento vigente y aprobado."""
    enrolamiento = Enrolamiento.objects.filter(persona=persona, vigente=True,
                                               estado=Enrolamiento.Estado.APROBADO).first()
    if enrolamiento is None:
        return None
    return (enrolamiento.imagenes.filter(tipo=ImagenCifrada.Tipo.SELFIE_ENROLAMIENTO,
                                         eliminada_en__isnull=True)
            .order_by("-creado_en").first())


def procesar(intento_id: int) -> None:
    """Tarea de django-q2: compara la selfie con la referencia y decide cómo sigue el intento."""
    intento = IntentoVerificacion.objects.select_related("token__instancia__persona").get(
        pk=intento_id)
    if not intento.procesando:
        return
    referencia = _referencia(intento.token.instancia.persona)
    if referencia is None:
        logger.error("El intento %s no tiene referencia de enrolamiento", intento_id)
        _decidir(intento, coincide=False, definitivo=True)
        return
    selfie = intento.imagenes.filter(tipo=ImagenCifrada.Tipo.SELFIE_VERIFICACION).latest("creado_en")
    try:
        r = servicio.comparar(cifrado.leer_cifrado(referencia.ruta_archivo, referencia.sha256),
                              cifrado.leer_cifrado(selfie.ruta_archivo, selfie.sha256),
                              detectores_referencia=[settings.BIOMETRIA_DETECTOR])
    except Exception:
        logger.exception("Falló la comparación del intento %s", intento_id)
        r = servicio.Resultado(False, None, settings.BIOMETRIA_UMBRAL, None, None, 0, "",
                               error="Error interno al comparar.")
    Comparacion.objects.create(
        imagen_referencia=referencia, imagen_sonda=selfie, modelo=settings.BIOMETRIA_MODELO,
        detector=settings.BIOMETRIA_DETECTOR, metrica_distancia=settings.BIOMETRIA_METRICA,
        distancia=r.distancia, umbral=r.umbral, coincide=r.coincide,
        antispoofing_real=r.antispoofing_real, antispoofing_puntaje=r.antispoofing_puntaje,
        duracion_ms=r.duracion_ms, version_deepface=r.version_deepface, error=r.error)
    _decidir(intento, r.coincide)


@transaction.atomic
def _decidir(intento: IntentoVerificacion, coincide: bool, definitivo: bool = False) -> None:
    intento.procesando = False
    if not definitivo:
        intento.intentos_faciales += 1
    agotado = definitivo or intento.intentos_faciales >= settings.BIOMETRIA_MAX_INTENTOS
    if coincide or agotado:
        intento.biometria_ok = coincide
        intento.revision_manual = not coincide  # lo resuelve el funcionario (S3-06)
        intento.finalizado_en = timezone.now()
        tokens.marcar_usado(intento.token)
        instancia = intento.token.instancia
        instancia.estado = InstanciaControl.Estado.COMPLETADA
        instancia.save(update_fields=["estado"])
    intento.save()
    if intento.finalizado_en:
        from apps.priorizacion import reglas
        reglas.clasificar(intento.token.instancia)  # motor de reglas (S3-01)


def estado_publico(intento: IntentoVerificacion) -> str:
    """Lo único que ve la persona; nunca el resultado, el puntaje ni la distancia (S2-05)."""
    if intento.procesando:
        return "PROCESANDO"
    if intento.finalizado_en:
        return "COMPLETADO"
    if intento.intentos_faciales > 0:
        return "REINTENTAR"
    return "EN_CURSO"
