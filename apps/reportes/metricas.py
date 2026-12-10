"""Tablero de métricas OE1 a OE4 (P-03), según la Tabla 4 del informe.

Cada métrica se calcula en un período [desde, hasta] de días locales (ambos inclusive) y se
compara con su criterio de éxito. Las fórmulas quedan escritas en la pantalla para que el
Capítulo IV las cite tal cual.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.db.models import Avg, Count, Q
from django.utils import timezone

from apps.biometria.models import Enrolamiento
from apps.notificaciones import servicios as notificaciones
from apps.notificaciones.models import EnvioNotificacion
from apps.personas.models import PersonaControlada
from apps.priorizacion import servicios as priorizacion
from apps.verificacion.models import InstanciaControl, IntentoVerificacion

from . import disponibilidad


@dataclass
class Metrica:
    objetivo: str          # OE1 … OE4
    nombre: str
    valor: float | None
    unidad: str            # "%", "s" o ""
    criterio: str          # texto de la Tabla 4
    cumple: bool | None    # None: sin datos
    formula: str
    detalle: str = ""


def _limites(desde: date, hasta: date) -> tuple[datetime, datetime]:
    inicio = timezone.make_aware(datetime.combine(desde, time.min))
    fin = timezone.make_aware(datetime.combine(hasta + timedelta(days=1), time.min))
    return inicio, fin


def _pct(parte: int, total: int) -> float | None:
    return round(100 * parte / total, 1) if total else None


def _cumple(valor, condicion) -> bool | None:
    return None if valor is None else condicion(valor)


def _precision(intento) -> float | None:
    """Precisión del GPS de la verificación; None si no se capturó ubicación.

    `suprimir_biometria` borra la latitud, la longitud y la precisión, pero conserva la distancia
    y el detalle de la clasificación, que guarda la precisión con que se clasificó el control.
    """
    if intento.precision_metros is not None:
        return intento.precision_metros
    if intento.distancia_metros is None:
        return None
    clasificacion = getattr(intento.token.instancia, "clasificacion", None)
    detalle = clasificacion.detalle if clasificacion else {}
    if detalle.get("intento") == intento.pk:
        return detalle.get("precision_metros")
    return None


def calcular(desde: date, hasta: date) -> list[Metrica]:
    inicio, fin = _limites(desde, hasta)
    m: list[Metrica] = []

    # --- OE1: enrolamiento ---------------------------------------------------------------
    enrolamientos = Enrolamiento.objects.filter(finalizado_en__gte=inicio, finalizado_en__lt=fin,
                                                duracion_segundos__isnull=False)
    promedio = enrolamientos.aggregate(p=Avg("duracion_segundos"))["p"]
    n_enrol = enrolamientos.count()
    maximo = max(enrolamientos.values_list("duracion_segundos", flat=True), default=None)
    m.append(Metrica(
        "OE1", "Tiempo promedio de enrolamiento", round(promedio, 1) if promedio else None, "s",
        "≤ 5 minutos (300 s)", _cumple(promedio, lambda v: v <= 300),
        "Promedio de la duración registrada por el sistema, desde que la persona acepta el "
        "consentimiento hasta que termina la comparación facial.",
        f"{n_enrol} enrolamiento{'s' if n_enrol != 1 else ''}"
        + (f"; el más largo, {maximo} s" if maximo else "")))

    intentos = IntentoVerificacion.objects.filter(iniciado_en__gte=inicio, iniciado_en__lt=fin)
    evaluados = intentos.filter(biometria_ok__isnull=False)
    exitosos = evaluados.filter(biometria_ok=True).count()
    tasa_bio = _pct(exitosos, evaluados.count())
    m.append(Metrica(
        "OE1", "Tasa de verificación biométrica exitosa", tasa_bio, "%", "≥ 95 %",
        _cumple(tasa_bio, lambda v: v >= 95),
        "Verificaciones en que el rostro se confirmó (con el reintento permitido) ÷ "
        "verificaciones en que se evaluó el rostro.",
        f"{exitosos} de {evaluados.count()}"))

    # --- OE2: ubicación y notificación ---------------------------------------------------
    con_run = list(intentos.filter(run_ok=True).select_related("token__instancia__clasificacion"))
    precisiones = [_precision(i) for i in con_run]
    validas = sum(1 for p in precisiones if p is not None and p <= settings.GPS_PRECISION_MAX_METROS)
    desconocidas = sum(1 for i, p in zip(con_run, precisiones)
                       if p is None and i.distancia_metros is not None)
    tasa_gps = _pct(validas, len(con_run))
    m.append(Metrica(
        "OE2", "Verificaciones con ubicación válida", tasa_gps, "%", "≥ 98 %",
        _cumple(tasa_gps, lambda v: v >= 98),
        f"Verificaciones con ubicación capturada y precisión de {settings.GPS_PRECISION_MAX_METROS}"
        " m o menos ÷ verificaciones que pasaron el RUN. Estar dentro o fuera de la geocerca "
        "no influye: eso lo mide el cumplimiento. Si la ubicación exacta ya se suprimió (Ley "
        "21.719), se usa la precisión que quedó en la clasificación del control.",
        f"{validas} de {len(con_run)}"
        + (f"; {desconocidas} con ubicación capturada pero sin precisión conocida"
           if desconocidas else "")))

    instancias = InstanciaControl.objects.filter(
        ventana_inicio__gte=inicio, ventana_inicio__lt=fin).exclude(
        tipo=InstanciaControl.Tipo.ENROLAMIENTO)
    # Entregada: el proveedor confirmó la entrega (o el servidor de correo la aceptó), o la
    # persona abrió el enlace. WhatsApp (Evolution) no siempre informa la entrega, pero nadie
    # abre un enlace que no recibió.
    notificadas = instancias.filter(envios__isnull=False).distinct()
    por_proveedor = notificadas.filter(notificaciones.ENTREGADO).distinct()
    por_apertura = notificadas.filter(tokens__intentos__isnull=False).distinct()
    entregadas = (por_proveedor | por_apertura).distinct().count()
    tasa_envio = _pct(entregadas, notificadas.count())
    envios = EnvioNotificacion.objects.filter(instancia__in=instancias)
    por_canal = (envios.values("canal").annotate(
        total=Count("pk"),
        ok=Count("pk", filter=Q(estado__in=[EnvioNotificacion.Estado.ENTREGADO,
                                            EnvioNotificacion.Estado.LEIDO])))
        .order_by("canal"))
    nombres = dict(EnvioNotificacion.Canal.choices)
    canales = "; ".join(f"{nombres.get(c['canal'], c['canal'])}: {c['total']} envío"
                        f"{'s' if c['total'] != 1 else ''}, {c['ok']} con entrega confirmada"
                        for c in por_canal)
    m.append(Metrica(
        "OE2", "Notificación entregada por algún canal", tasa_envio, "%", "≥ 99 %",
        _cumple(tasa_envio, lambda v: v >= 99),
        "Controles con el mensaje entregado ÷ controles notificados. Cuenta como entregado si "
        "el proveedor confirmó la entrega, si el servidor de correo lo aceptó (SMTP no informa "
        "la entrega final) o si la persona abrió el enlace del mensaje.",
        f"{entregadas} de {notificadas.count()} ({por_proveedor.count()} confirmados por el "
        f"proveedor, {por_apertura.count()} con el enlace abierto)"
        + (f" · {canales}" if canales else "")))

    # --- OE3: reducción de visitas -------------------------------------------------------
    oe3 = priorizacion.indicadores(hasta, (hasta - desde).days + 1)
    m.append(Metrica(
        "OE3", "Reducción de visitas a personas cumplidoras", oe3["reduccion"], "%", "≥ 40 %",
        _cumple(oe3["reduccion"], lambda v: v >= 40),
        "1 − visitas con la persona presente ÷ (controles verificados + visitas con la persona "
        "presente). Supone que sin el sistema se visitaría a todos los cumplidores.",
        f"{oe3['verificados']} controles verificados, {oe3['presentes']} visitas con la "
        f"persona presente, {oe3['visitas']} visitas en total"))

    # --- OE4: piloto ---------------------------------------------------------------------
    usuarios = (PersonaControlada.objects
                .filter(consentimientos__isnull=False,
                        enrolamientos__estado=Enrolamiento.Estado.APROBADO,
                        instancias__in=instancias)
                .distinct().count())
    m.append(Metrica(
        "OE4", "Usuarios en el piloto", usuarios, "", "= 5", usuarios >= 5,
        "Personas con consentimiento registrado y enrolamiento aprobado que recibieron al menos "
        "un control en el período.", ""))

    ahora = timezone.now()
    r = disponibilidad.resumir(desde=inicio, hasta=min(fin, ahora))
    m.append(Metrica(
        "OE4", "Disponibilidad del sistema",
        round(r.porcentaje, 2) if r.porcentaje is not None else None, "%", "≥ 99 %", r.cumple,
        "Tiempo con el sitio respondiendo por su dirección pública ÷ tiempo medido (monitor de "
        "disponibilidad, P-02).",
        f"{r.horas_total:.1f} h medidas, {r.minutos_no_disponible:.0f} min sin servicio, "
        f"{len(r.incidentes)} incidente{'s' if len(r.incidentes) != 1 else ''}"
        if r.chequeos else "sin chequeos en el período"))
    return m
