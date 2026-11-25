"""Listado priorizado, mapa e indicadores (S3-02, S3-03 y S3-05)."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from apps.verificacion.models import InstanciaControl, IntentoVerificacion

from . import reglas
from .models import Clasificacion, VisitaPresencial

R = Clasificacion.Resultado
ORDEN_PRIORIDAD = {"ALTA": 0, "MEDIA": 1, "BAJA": 3, "PENDIENTE": 2}
# Dentro de una misma prioridad, el resultado más grave primero
GRAVEDAD = [R.ALERTA_SEGURIDAD, R.ALERTA_TIEMPO, R.ALERTA_GPS_BIOMETRIA, R.ALERTA_GPS,
            R.ALERTA_BIOMETRIA, R.ALERTA_BAJA_CONFIANZA, R.VERIFICADO]
ABIERTAS = [InstanciaControl.Estado.PENDIENTE, InstanciaControl.Estado.EN_CURSO]


def rango_dia(dia: date) -> tuple[datetime, datetime]:
    inicio = timezone.make_aware(datetime.combine(dia, time.min))
    return inicio, inicio + timedelta(days=1)


@dataclass
class Fila:
    """Una persona en el listado: su caso más grave del día."""
    persona: object
    domicilio: object
    instancia: object
    clasificacion: Clasificacion | None
    intento: IntentoVerificacion | None
    visita: VisitaPresencial | None

    @property
    def prioridad(self) -> str:
        return self.clasificacion.prioridad if self.clasificacion else "PENDIENTE"

    @property
    def regla_texto(self) -> str:
        return reglas.DESCRIPCION.get(self.clasificacion.regla_codigo, "") \
            if self.clasificacion else "La persona aún está dentro de su ventana"

    @property
    def hora(self):
        if self.intento and self.intento.finalizado_en:
            return timezone.localtime(self.intento.finalizado_en)
        return None

    @property
    def en_revision(self) -> bool:
        c = self.clasificacion
        return bool(c and c.resultado in (R.ALERTA_BIOMETRIA, R.ALERTA_GPS_BIOMETRIA)
                    and not c.reclasificada_por_id)

    @property
    def orden(self):
        c = self.clasificacion
        gravedad = GRAVEDAD.index(c.resultado) if c else 0
        return (ORDEN_PRIORIDAD[self.prioridad], gravedad, self.instancia.ventana_inicio)


def _intento(instancia) -> IntentoVerificacion | None:
    """El intento que cuenta: el terminado o, si no hay, el último iniciado."""
    intentos = sorted(
        (i for t in instancia.tokens.all() for i in t.intentos.all()),
        key=lambda i: (i.finalizado_en is not None, i.iniciado_en), reverse=True)
    return intentos[0] if intentos else None


def listado(dia: date, comuna: str = "", prioridad: str = "") -> list[Fila]:
    """Una fila por persona con la instancia más grave del día (D14).

    Las instancias abiertas sin clasificar aparecen como «Pendiente» (D13). Las alertas
    provisorias de una instancia abierta no cuentan hasta que se cierre.
    """
    desde, hasta = rango_dia(dia)
    instancias = (InstanciaControl.objects
                  .exclude(tipo=InstanciaControl.Tipo.ENROLAMIENTO)
                  .filter(ventana_inicio__gte=desde, ventana_inicio__lt=hasta)
                  .select_related("persona", "clasificacion")
                  .prefetch_related("tokens__intentos", "persona__domicilios"))
    # Hasta el día siguiente: en la reclusión nocturna la visita suele pasar de medianoche
    visitas = {v.persona_id: v for v in VisitaPresencial.objects.filter(
        fecha_visita__gte=desde, fecha_visita__lt=hasta + timedelta(days=1)
    ).order_by("fecha_visita")}  # queda la última de cada persona
    mejores: dict[int, Fila] = {}
    for instancia in instancias:
        clasificacion = getattr(instancia, "clasificacion", None)
        if instancia.estado in ABIERTAS:
            clasificacion = None
        elif clasificacion is None:
            continue  # cerrada sin clasificar: persona dada de baja
        domicilio = next((d for d in instancia.persona.domicilios.all() if d.vigente), None)
        fila = Fila(instancia.persona, domicilio, instancia, clasificacion, _intento(instancia),
                    visitas.get(instancia.persona_id))
        actual = mejores.get(instancia.persona_id)
        if actual is None or fila.orden < actual.orden:
            mejores[instancia.persona_id] = fila
    filas = sorted(mejores.values(), key=lambda f: f.orden)
    if comuna:
        filas = [f for f in filas if f.domicilio and f.domicilio.comuna == comuna]
    if prioridad:
        filas = [f for f in filas if f.prioridad == prioridad]
    return filas


def conteo(filas: list[Fila]) -> dict:
    total = {"ALTA": 0, "MEDIA": 0, "BAJA": 0, "PENDIENTE": 0}
    for f in filas:
        total[f.prioridad] += 1
    return total


def ultima_ubicacion(persona, hasta: datetime) -> IntentoVerificacion | None:
    return (IntentoVerificacion.objects
            .filter(token__instancia__persona=persona, latitud__isnull=False,
                    iniciado_en__lt=hasta)
            .order_by("-iniciado_en").first())


def datos_mapa(filas: list[Fila], dia: date) -> list[dict]:
    """Solo lo necesario para dibujar: sin RUN ni datos biométricos."""
    _, hasta = rango_dia(dia)
    puntos = []
    for f in filas:
        if f.domicilio is None:
            continue
        ultima = ultima_ubicacion(f.persona, hasta)
        puntos.append({
            "id": f.persona.pk,
            "nombre": f.persona.nombre_completo,
            "comuna": f.domicilio.comuna,
            "direccion": f.domicilio.direccion_texto,
            "lat": float(f.domicilio.latitud), "lon": float(f.domicilio.longitud),
            "radio": f.domicilio.radio_metros,
            "prioridad": f.prioridad,
            "resultado": (f.clasificacion.get_resultado_display() if f.clasificacion
                          else "Pendiente"),
            "regla": f.clasificacion.regla_codigo if f.clasificacion else "",
            "ultima": ({"lat": float(ultima.latitud), "lon": float(ultima.longitud),
                        "precision": ultima.precision_metros,
                        "distancia": (round(ultima.distancia_metros)
                                      if ultima.distancia_metros is not None else None),
                        "hora": timezone.localtime(ultima.iniciado_en).strftime("%d-%m %H:%M")}
                       if ultima else None),
        })
    return puntos


def indicadores(hasta: date, dias: int) -> dict:
    """Métricas del OE3 en los últimos `dias` días, terminando en `hasta` (inclusive).

    Reducción de visitas a cumplidores (D15):
        reducción = 1 − visitas PRESENTE ÷ (verificaciones VERIFICADO + visitas PRESENTE)
    Supuestos: sin el SVR se visitaría a todos los cumplidores, y un VERIFICADO cumple.
    """
    primer_dia = hasta - timedelta(days=dias - 1)
    desde, _ = rango_dia(primer_dia)
    _, fin = rango_dia(hasta)
    clasificaciones = list(Clasificacion.objects.filter(
        instancia__ventana_inicio__gte=desde, instancia__ventana_inicio__lt=fin)
        .select_related("instancia"))
    visitas = VisitaPresencial.objects.filter(fecha_visita__gte=desde, fecha_visita__lt=fin)

    verificados = sum(1 for c in clasificaciones if c.resultado == R.VERIFICADO)
    presentes = visitas.filter(resultado=VisitaPresencial.Resultado.PRESENTE).count()
    cumplidores = verificados + presentes
    reduccion = round(100 * (1 - presentes / cumplidores)) if cumplidores else None

    dias_lista = [primer_dia + timedelta(days=i) for i in range(dias)]
    por_dia = {d: [0, 0] for d in dias_lista}
    tipos: dict[str, int] = {}
    for c in clasificaciones:
        dia = timezone.localtime(c.instancia.ventana_inicio).date()
        if dia in por_dia:
            por_dia[dia][0 if c.resultado == R.VERIFICADO else 1] += 1
        if c.resultado != R.VERIFICADO:
            etiqueta = c.get_resultado_display()
            tipos[etiqueta] = tipos.get(etiqueta, 0) + 1
    tipos_orden = sorted(tipos.items(), key=lambda t: -t[1])
    total = len(clasificaciones)
    return {
        "desde": primer_dia, "hasta": hasta, "dias": dias,
        "instancias": total,
        "verificados": verificados,
        "cumplimiento": round(100 * verificados / total) if total else None,
        "visitas": visitas.count(),
        "presentes": presentes,
        "cumplidores": cumplidores,
        "reduccion": reduccion,
        "graficos": {
            "dias": [d.strftime("%d-%m") for d in dias_lista],
            "verificados": [por_dia[d][0] for d in dias_lista],
            "alertas": [por_dia[d][1] for d in dias_lista],
            "tipos": [t for t, _ in tipos_orden],
            "cantidades": [n for _, n in tipos_orden],
        },
    }
