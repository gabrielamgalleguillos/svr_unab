"""Monitor de disponibilidad del piloto (P-02, OE4: disponibilidad igual o superior al 99 %).

Cada minuto el procesador de tareas pide /salud/ por la dirección pública (SITIO_URL, la del
túnel), así se comprueba el camino completo: Cloudflare, túnel, servidor y base de datos.

Cálculo: cada chequeo cubre el tiempo hasta el siguiente.
- Si respondió bien, ese tramo cuenta como disponible, hasta un máximo de TOLERANCIA.
- Si falló, el tramo cuenta como no disponible.
- Si pasan más de TOLERANCIA sin chequeos, el exceso cuenta como no disponible: el equipo
  estaba apagado o suspendido, o el procesador de tareas detenido, y nadie podía entrar.
"""
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import requests
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from .models import ChequeoDisponibilidad

META = 99.0                         # % comprometido en el OE4
TOLERANCIA = timedelta(minutes=2)   # chequeo cada minuto + margen por el retraso de la cola
TIEMPO_ESPERA = 10                  # segundos


def chequear() -> ChequeoDisponibilidad:
    """Tarea programada cada minuto (comando programar_tareas)."""
    url = settings.SITIO_URL.rstrip("/") + reverse("core:salud")
    inicio = time.monotonic()
    codigo, ok, error = None, False, ""
    try:
        respuesta = requests.get(url, timeout=TIEMPO_ESPERA,
                                 headers={"User-Agent": "SVR-monitor-disponibilidad"})
        codigo = respuesta.status_code
        ok = codigo == 200 and respuesta.json().get("estado") == "ok"
        if not ok:
            error = f"HTTP {codigo}"
    except (requests.RequestException, ValueError) as e:
        error = type(e).__name__
    latencia = round((time.monotonic() - inicio) * 1000)
    return ChequeoDisponibilidad.objects.create(url=url[:255], codigo_http=codigo,
                                                latencia_ms=latencia, ok=ok, error=error[:120])


@dataclass
class Incidente:
    inicio: datetime
    fin: datetime
    causa: str

    @property
    def minutos(self) -> float:
        return (self.fin - self.inicio).total_seconds() / 60


@dataclass
class Resumen:
    desde: datetime | None
    hasta: datetime | None
    disponible: timedelta = timedelta()
    no_disponible: timedelta = timedelta()
    chequeos: int = 0
    fallidos: int = 0
    latencia_promedio: float | None = None
    incidentes: list = field(default_factory=list)
    dias: list = field(default_factory=list)  # (fecha, % disponible, minutos caído)

    @property
    def total(self) -> timedelta:
        return self.disponible + self.no_disponible

    @property
    def horas_total(self) -> float:
        return self.total.total_seconds() / 3600

    @property
    def minutos_no_disponible(self) -> float:
        return self.no_disponible.total_seconds() / 60

    @property
    def porcentaje(self) -> float | None:
        if not self.total:
            return None
        return 100 * self.disponible / self.total

    @property
    def cumple(self) -> bool | None:
        return None if self.porcentaje is None else self.porcentaje >= META


SIN_CHEQUEOS = "Sin chequeos: equipo apagado o suspendido, o procesador de tareas detenido"


def _tramos(chequeos, hasta):
    """(inicio, fin, disponible, causa) entre cada chequeo y el siguiente (o «hasta»)."""
    for actual, siguiente in zip(chequeos, chequeos[1:] + [None]):
        inicio = actual.creado_en
        fin = siguiente.creado_en if siguiente else hasta
        if fin <= inicio:
            continue
        if not actual.ok:
            yield inicio, fin, False, f"El sitio no respondió bien ({actual.error or 'error'})"
            continue
        corte = min(fin, inicio + TOLERANCIA)
        yield inicio, corte, True, ""
        if fin > corte:
            yield corte, fin, False, SIN_CHEQUEOS


def resumir(desde: datetime | None = None, hasta: datetime | None = None) -> Resumen:
    """Disponibilidad entre «desde» (por omisión, el primer chequeo) y «hasta» (ahora)."""
    hasta = hasta or timezone.now()
    consulta = ChequeoDisponibilidad.objects.filter(creado_en__lte=hasta).order_by("creado_en")
    if desde:
        consulta = consulta.filter(creado_en__gte=desde)
    chequeos = list(consulta)
    r = Resumen(desde=chequeos[0].creado_en if chequeos else desde, hasta=hasta)
    if not chequeos:
        return r
    r.chequeos = len(chequeos)
    r.fallidos = sum(1 for c in chequeos if not c.ok)
    latencias = [c.latencia_ms for c in chequeos if c.ok and c.latencia_ms is not None]
    r.latencia_promedio = sum(latencias) / len(latencias) if latencias else None

    por_dia = {}  # fecha local -> [disponible, no disponible]
    for inicio, fin, disponible, causa in _tramos(chequeos, hasta):
        duracion = fin - inicio
        if disponible:
            r.disponible += duracion
        else:
            r.no_disponible += duracion
            previo = r.incidentes[-1] if r.incidentes else None
            if previo and previo.fin == inicio and previo.causa == causa:
                previo.fin = fin
            else:
                r.incidentes.append(Incidente(inicio, fin, causa))
        # Reparte el tramo entre los días locales que toca
        cursor = inicio
        while cursor < fin:
            local = timezone.localtime(cursor)
            medianoche = timezone.make_aware(datetime.combine(local.date() + timedelta(days=1),
                                                              datetime.min.time()))
            tramo_fin = min(fin, medianoche)
            dia = por_dia.setdefault(local.date(), [timedelta(), timedelta()])
            dia[0 if disponible else 1] += tramo_fin - cursor
            cursor = tramo_fin
    r.dias = [(fecha, 100 * ok / (ok + no) if (ok + no) else None, no.total_seconds() / 60)
              for fecha, (ok, no) in sorted(por_dia.items())]
    r.incidentes.reverse()  # los más recientes primero
    return r
