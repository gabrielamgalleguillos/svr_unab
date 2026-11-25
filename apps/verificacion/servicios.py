"""Instancias de control, muestras aleatorias, alertas y geocerca (OE2)."""
import math
import random
import secrets
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.personas.models import PersonaControlada
from apps.priorizacion.models import Clasificacion

from .models import InstanciaControl, IntentoVerificacion, MuestraAleatoria

RADIO_TIERRA_M = 6_371_000
ABIERTAS = [InstanciaControl.Estado.PENDIENTE, InstanciaControl.Estado.EN_CURSO]
# Una alerta más grave no se reemplaza por una menos grave
GRAVEDAD = [Clasificacion.Resultado.ALERTA_BAJA_CONFIANZA, Clasificacion.Resultado.ALERTA_TIEMPO,
            Clasificacion.Resultado.ALERTA_SEGURIDAD]


def distancia_metros(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Fórmula de Haversine. Se calcula siempre en el servidor."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * RADIO_TIERRA_M * math.asin(math.sqrt(a))


def elegibles():
    """Personas a las que se les puede pedir un control hoy."""
    hoy = timezone.localdate()
    return PersonaControlada.objects.filter(estado=PersonaControlada.Estado.ACTIVA,
                                            fecha_inicio_pena__lte=hoy, fecha_fin_pena__gte=hoy)


def crear_instancia(persona, tipo: str, solicitada_por=None, muestra=None) -> InstanciaControl:
    """La ventana incluye el enlace de 2 horas y los 30 minutos de tolerancia.
    El token no se crea aquí: lo emite la tarea de envío, para que no pase por la cola."""
    ahora = timezone.now()
    fin = ahora + timedelta(hours=settings.TOKEN_HORAS_EXPIRACION,
                            minutes=settings.TOLERANCIA_MINUTOS)
    return InstanciaControl.objects.create(persona=persona, tipo=tipo, ventana_inicio=ahora,
                                           ventana_fin=fin, solicitada_por=solicitada_por,
                                           muestra=muestra)


def seleccionar_muestra(candidatas: list, tamano: int, semilla: str) -> list:
    """Selección reproducible: con la misma semilla y candidatas sale la misma muestra."""
    orden = sorted(candidatas, key=lambda p: p.pk)
    return random.Random(semilla).sample(orden, min(tamano, len(orden)))


def crear_muestra(funcionario, candidatas: list, tamano: int, criterio: dict) -> MuestraAleatoria:
    """Registra la selección (S2-08) y crea una instancia por persona elegida."""
    semilla = secrets.token_hex(16)
    elegidas = seleccionar_muestra(candidatas, tamano, semilla)
    with transaction.atomic():
        muestra = MuestraAleatoria.objects.create(
            funcionario=funcionario, tamano=len(elegidas), semilla=semilla,
            criterio={**criterio, "candidatas": sorted(p.pk for p in candidatas)})
        for persona in elegidas:
            crear_instancia(persona, InstanciaControl.Tipo.ALEATORIA, funcionario, muestra)
    return muestra


def registrar_alerta(instancia, resultado: str, regla: str, prioridad: str, **detalle) -> None:
    """Deja la alerta en la clasificación de la instancia con la regla que la generó."""
    with transaction.atomic():
        actual = Clasificacion.objects.select_for_update().filter(instancia=instancia).first()
        if actual is None:
            Clasificacion.objects.create(instancia=instancia, resultado=resultado,
                                         prioridad=prioridad, regla_codigo=regla, detalle=detalle)
        elif actual.resultado in GRAVEDAD and GRAVEDAD.index(resultado) > GRAVEDAD.index(
                actual.resultado):
            actual.resultado, actual.prioridad = resultado, prioridad
            actual.regla_codigo, actual.detalle = regla, detalle
            actual.save(update_fields=["resultado", "prioridad", "regla_codigo", "detalle"])


def alerta_seguridad(token) -> None:
    """Con la instancia cerrada la clasifica el motor, que guarda las entradas evaluadas y
    reemplaza incluso un VERIFICADO; abierta, queda la alerta provisoria."""
    instancia = token.instancia
    if instancia.estado in ABIERTAS:
        registrar_alerta(instancia, Clasificacion.Resultado.ALERTA_SEGURIDAD, "R-SEG-01",
                         Clasificacion.Prioridad.ALTA, token=token.pk)
    else:
        from apps.priorizacion import reglas
        reglas.clasificar(instancia)


def alerta_tiempo(instancia) -> None:
    registrar_alerta(instancia, Clasificacion.Resultado.ALERTA_TIEMPO, "R-TMP-01",
                     Clasificacion.Prioridad.ALTA)


def registrar_ubicacion(intento: IntentoVerificacion, latitud: float, longitud: float,
                        precision: float) -> None:
    """Guarda lo que informó el navegador y calcula la distancia a la geocerca."""
    intento.latitud = Decimal(str(round(latitud, 6)))
    intento.longitud = Decimal(str(round(longitud, 6)))
    intento.precision_metros = precision
    domicilio = intento.token.instancia.persona.domicilio_vigente
    if domicilio:
        intento.distancia_metros = distancia_metros(latitud, longitud, float(domicilio.latitud),
                                                    float(domicilio.longitud))
        intento.dentro_geocerca = intento.distancia_metros <= domicilio.radio_metros
    intento.save(update_fields=["latitud", "longitud", "precision_metros", "distancia_metros",
                                "dentro_geocerca"])
    if precision > settings.GPS_PRECISION_MAX_METROS:
        registrar_alerta(intento.token.instancia, Clasificacion.Resultado.ALERTA_BAJA_CONFIANZA,
                         "R-PRE-01", Clasificacion.Prioridad.MEDIA, precision_metros=precision)
