from datetime import timedelta

from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from apps.personas.models import PersonaControlada
from apps.priorizacion.models import Clasificacion

from .forms import LoginForm


class LoginView(auth_views.LoginView):
    template_name = "core/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


def _rango_hoy():
    inicio = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return inicio, inicio + timedelta(days=1)


@login_required
def inicio(request):
    desde, hasta = _rango_hoy()
    clasificaciones_hoy = Clasificacion.objects.filter(creado_en__gte=desde, creado_en__lt=hasta)
    personas = PersonaControlada.objects.exclude(estado=PersonaControlada.Estado.BAJA)
    contexto = {
        "total_personas": personas.count(),
        "enroladas": personas.filter(estado=PersonaControlada.Estado.ACTIVA).count(),
        "verificados_hoy": clasificaciones_hoy.filter(
            resultado=Clasificacion.Resultado.VERIFICADO).count(),
        "alertas_hoy": clasificaciones_hoy.filter(resultado__startswith="ALERTA").count(),
        "personas": personas.order_by("-creado_en")[:20],
    }
    return render(request, "core/inicio.html", contexto)


def salud(request):
    """Usado por el monitor de disponibilidad del piloto (OE4)."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return JsonResponse({"estado": "ok", "hora": timezone.localtime().isoformat()})
    except Exception:
        return JsonResponse({"estado": "error"}, status=503)
