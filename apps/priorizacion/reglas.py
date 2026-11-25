"""Motor de reglas de priorización (S3-01, flujo 3 del informe).

Cada instancia de control se clasifica una sola vez, al cerrarse: cuando se completa, cuando
vence o cuando alguien reutiliza su enlace. Las reglas se evalúan en orden y la primera que
aplica define el resultado; su código, su versión y las entradas evaluadas quedan guardados
para justificar la prioridad.

| Orden | Código   | Condición                                         | Resultado            | Prioridad |
|-------|----------|---------------------------------------------------|----------------------|-----------|
| 1     | R-SEG-01 | Se intentó reutilizar el enlace                   | ALERTA_SEGURIDAD     | ALTA      |
| 2     | R-TMP-01 | Venció, o la selfie llegó después de la ventana   | ALERTA_TIEMPO        | ALTA      |
| 3     | R-GEO-01 | Fuera de la geocerca y rostro aceptado            | ALERTA_GPS           | ALTA      |
| 4     | R-MIX-01 | Fuera de la geocerca y rostro no aceptado         | ALERTA_GPS_BIOMETRIA | ALTA      |
| 5     | R-BIO-01 | Dentro de la geocerca y rostro no aceptado        | ALERTA_BIOMETRIA     | MEDIA     |
| 6     | R-PRE-01 | Precisión del GPS sobre el umbral (100 m)         | ALERTA_BAJA_CONFIANZA| MEDIA     |
| 7     | R-OK-01  | Dentro de la geocerca, rostro aceptado, a tiempo  | VERIFICADO           | BAJA      |

R-EXP-01 (enlace vencido y reenviado) no se guarda: la instancia sigue abierta y el listado la
muestra como «Pendiente».
"""
from dataclasses import dataclass, field

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.biometria.models import ImagenCifrada
from apps.verificacion.models import EventoSeguridad, InstanciaControl, IntentoVerificacion

from .models import Clasificacion

VERSION = "1"
R = Clasificacion.Resultado
P = Clasificacion.Prioridad

# Descripción de cada regla, para las pantallas y la exportación
DESCRIPCION = {
    "R-SEG-01": "Se intentó reutilizar el enlace desde otro dispositivo",
    "R-TMP-01": "No completó la verificación dentro de la ventana",
    "R-GEO-01": "Verificó su identidad, pero fuera de la geocerca del domicilio",
    "R-MIX-01": "Fuera de la geocerca y sin confirmar su identidad",
    "R-BIO-01": "Dentro de la geocerca, pero el rostro no se confirmó en 2 intentos",
    "R-PRE-01": "La precisión del GPS supera el umbral permitido",
    "R-OK-01": "Dentro de la geocerca, identidad confirmada y a tiempo",
    "R-MAN-01": "Reclasificada por un funcionario en la revisión manual",
}


@dataclass
class Evaluacion:
    resultado: str
    prioridad: str
    regla: str
    detalle: dict = field(default_factory=dict)


def _intento_final(instancia) -> IntentoVerificacion | None:
    return (IntentoVerificacion.objects.filter(token__instancia=instancia,
                                               finalizado_en__isnull=False)
            .order_by("-finalizado_en").first())


def _hora_selfie(intento) -> timezone.datetime | None:
    """Cuándo la persona entregó su última foto: es lo que cuenta para el plazo, no cuándo
    terminó la comparación, que puede quedar en cola."""
    imagen = (ImagenCifrada.objects.filter(intento=intento,
                                           tipo=ImagenCifrada.Tipo.SELFIE_VERIFICACION)
              .order_by("-creado_en").first())
    return imagen.creado_en if imagen else None


def evaluar(instancia: InstanciaControl) -> Evaluacion | None:
    """Aplica las reglas en orden. Devuelve None si la instancia sigue abierta."""
    reuso = EventoSeguridad.objects.filter(token__instancia=instancia,
                                           tipo=EventoSeguridad.Tipo.REUSO_TOKEN).count()
    if reuso:
        return Evaluacion(R.ALERTA_SEGURIDAD, P.ALTA, "R-SEG-01", {"reutilizaciones": reuso})

    if instancia.estado == InstanciaControl.Estado.EXPIRADA:
        return Evaluacion(R.ALERTA_TIEMPO, P.ALTA, "R-TMP-01",
                          {"ventana_fin": instancia.ventana_fin.isoformat(), "completada": False})
    if instancia.estado != InstanciaControl.Estado.COMPLETADA:
        return None
    intento = _intento_final(instancia)
    if intento is None:  # no debería ocurrir: completada sin intento terminado
        return Evaluacion(R.ALERTA_TIEMPO, P.ALTA, "R-TMP-01", {"completada": False})

    entregada = _hora_selfie(intento) or intento.finalizado_en
    dentro = intento.dentro_geocerca is True  # sin domicilio no se puede acreditar
    rostro = intento.biometria_ok is True
    detalle = {
        "intento": intento.pk,
        "distancia_metros": (round(intento.distancia_metros, 1)
                             if intento.distancia_metros is not None else None),
        "dentro_geocerca": intento.dentro_geocerca,
        "precision_metros": intento.precision_metros,
        "biometria_ok": intento.biometria_ok,
        "intentos_faciales": intento.intentos_faciales,
        "selfie_entregada": entregada.isoformat(),
        "ventana_fin": instancia.ventana_fin.isoformat(),
    }
    if entregada > instancia.ventana_fin:
        return Evaluacion(R.ALERTA_TIEMPO, P.ALTA, "R-TMP-01", detalle)
    if not dentro and rostro:
        return Evaluacion(R.ALERTA_GPS, P.ALTA, "R-GEO-01", detalle)
    if not dentro:
        return Evaluacion(R.ALERTA_GPS_BIOMETRIA, P.ALTA, "R-MIX-01", detalle)
    if not rostro:
        return Evaluacion(R.ALERTA_BIOMETRIA, P.MEDIA, "R-BIO-01", detalle)
    if (intento.precision_metros or 0) > settings.GPS_PRECISION_MAX_METROS:
        return Evaluacion(R.ALERTA_BAJA_CONFIANZA, P.MEDIA, "R-PRE-01", detalle)
    return Evaluacion(R.VERIFICADO, P.BAJA, "R-OK-01", detalle)


def clasificar(instancia: InstanciaControl) -> Clasificacion | None:
    """Guarda (o actualiza) la clasificación de la instancia.

    Reemplaza las alertas provisorias del Sprint 2. Una decisión de la revisión manual no se
    sobrescribe, salvo por una alerta de seguridad, que es un hecho nuevo.
    """
    evaluacion = evaluar(instancia)
    if evaluacion is None:
        return None
    with transaction.atomic():
        actual = (Clasificacion.objects.select_for_update()
                  .filter(instancia=instancia).first())
        if actual is None:
            return Clasificacion.objects.create(
                instancia=instancia, resultado=evaluacion.resultado,
                prioridad=evaluacion.prioridad, regla_codigo=evaluacion.regla,
                regla_version=VERSION, detalle=evaluacion.detalle)
        if actual.reclasificada_por_id and evaluacion.resultado != R.ALERTA_SEGURIDAD:
            return actual
        actual.resultado, actual.prioridad = evaluacion.resultado, evaluacion.prioridad
        actual.regla_codigo, actual.regla_version = evaluacion.regla, VERSION
        actual.detalle = evaluacion.detalle
        actual.save(update_fields=["resultado", "prioridad", "regla_codigo", "regla_version",
                                   "detalle"])
        return actual


@transaction.atomic
def reclasificar(clasificacion: Clasificacion, confirmar: bool, motivo: str, usuario) -> None:
    """Revisión manual (S3-06). Conserva la regla original y registra quién decidió.

    - Confirmar identidad: el rostro se da por bueno y se vuelve a decidir con la geocerca
      (dentro → VERIFICADO; fuera → ALERTA_GPS).
    - Mantener la alerta: el resultado no cambia, pero queda la decisión y su fundamento.
    """
    clasificacion = Clasificacion.objects.select_for_update().get(pk=clasificacion.pk)
    if not clasificacion.resultado_original:
        clasificacion.resultado_original = clasificacion.resultado
        clasificacion.regla_original = clasificacion.regla_codigo
    if confirmar:
        dentro = clasificacion.detalle.get("dentro_geocerca") is True
        clasificacion.resultado = R.VERIFICADO if dentro else R.ALERTA_GPS
        clasificacion.prioridad = P.BAJA if dentro else P.ALTA
        clasificacion.regla_codigo = "R-MAN-01"
    clasificacion.reclasificada_por = usuario
    clasificacion.reclasificada_en = timezone.now()
    clasificacion.motivo_reclasificacion = motivo
    clasificacion.save()
    IntentoVerificacion.objects.filter(pk=clasificacion.detalle.get("intento")).update(
        revision_manual=False)
