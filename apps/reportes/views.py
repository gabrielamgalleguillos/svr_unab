from datetime import datetime

from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.core.usuarios import solo_superusuario

from . import disponibilidad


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
    resumen = disponibilidad.resumir(desde=desde)
    ultimo = disponibilidad.ChequeoDisponibilidad.objects.order_by("-creado_en").first()
    return render(request, "reportes/disponibilidad.html", {
        "r": resumen, "meta": disponibilidad.META, "ultimo": ultimo,
        "desde_texto": request.GET.get("desde", "") if desde else "",
        "incidentes": resumen.incidentes[:30],
    })
