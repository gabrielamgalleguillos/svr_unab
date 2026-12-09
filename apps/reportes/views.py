from datetime import datetime, timedelta

import csv

from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.core.usuarios import solo_superusuario

from . import disponibilidad, metricas


def _fecha(texto):
    try:
        return timezone.make_aware(datetime.strptime(texto, "%Y-%m-%d"))
    except (TypeError, ValueError):
        return None


@require_GET
@solo_superusuario
def vista_disponibilidad(request):
    """Monitor de disponibilidad del piloto (P-02), solo para la responsable del proyecto.

    Es un indicador del proyecto (OE4), no una herramienta de los roles de Carabineros.
    Por omisión muestra desde el primer chequeo.
    """
    desde = _fecha(request.GET.get("desde"))
    hasta = _fecha(request.GET.get("hasta"))
    if hasta:
        hasta += timedelta(days=1)  # incluye el día completo
    hasta = min(hasta, timezone.now()) if hasta else None
    resumen = disponibilidad.resumir(desde=desde, hasta=hasta)
    ultimo = disponibilidad.ChequeoDisponibilidad.objects.order_by("-creado_en").first()
    return render(request, "reportes/disponibilidad.html", {
        "r": resumen, "meta": disponibilidad.META, "ultimo": ultimo,
        "desde_texto": request.GET.get("desde", "") if desde else "",
        "hasta_texto": request.GET.get("hasta", "") if hasta else "",
        "incidentes": resumen.incidentes[:30],
    })


def _dia(texto, por_omision):
    try:
        return datetime.strptime(texto, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return por_omision


@require_GET
@solo_superusuario
def vista_metricas(request):
    """Tablero de métricas OE1 a OE4 (P-03), solo para la responsable del proyecto.

    Por omisión, los últimos 14 días. Con ?formato=csv descarga la tabla para el Capítulo IV.
    """
    hoy = timezone.localdate()
    hasta = _dia(request.GET.get("hasta"), hoy)
    desde = _dia(request.GET.get("desde"), hasta - timedelta(days=13))
    if desde > hasta:
        desde, hasta = hasta, desde
    filas = metricas.calcular(desde, hasta)
    if request.GET.get("formato") == "csv":
        respuesta = HttpResponse(content_type="text/csv; charset=utf-8")
        respuesta["Content-Disposition"] = (
            f'attachment; filename="metricas_{desde:%Y%m%d}_{hasta:%Y%m%d}.csv"')
        respuesta.write("﻿")  # para que Excel lea bien los acentos
        escritor = csv.writer(respuesta, delimiter=";")
        escritor.writerow(["Objetivo", "Métrica", "Valor", "Unidad", "Criterio de éxito",
                           "Cumple", "Detalle", "Fórmula", "Período"])
        for f in filas:
            valor = "" if f.valor is None else str(f.valor).replace(".", ",")
            cumple = "Sin datos" if f.cumple is None else ("Sí" if f.cumple else "No")
            escritor.writerow([f.objetivo, f.nombre, valor, f.unidad, f.criterio, cumple,
                               f.detalle, f.formula, f"{desde:%d-%m-%Y} al {hasta:%d-%m-%Y}"])
        return respuesta
    return render(request, "reportes/metricas.html", {
        "filas": filas, "desde": desde, "hasta": hasta,
        "cumplen": sum(1 for f in filas if f.cumple),
        "sin_datos": sum(1 for f in filas if f.cumple is None),
    })
