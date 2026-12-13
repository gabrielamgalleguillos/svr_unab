from datetime import timedelta

from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.db import connection
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin

from apps.personas.models import PersonaControlada
from apps.priorizacion.models import Clasificacion

from . import manuales, roles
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


@login_required
def ayuda(request):
    """Muestra al usuario el manual en PDF de su propio rol."""
    clave = manuales.rol_manual(request.user)
    contexto = {"clave": clave}
    if clave:
        contexto.update(titulo_rol=manuales.MANUALES[clave][1],
                        disponible=manuales.ruta_pdf(clave).exists())
    return render(request, "core/ayuda.html", contexto)


@login_required
@xframe_options_sameorigin
def manual_ver(request):
    """El manual del rol como página, para leerlo dentro de Ayuda en cualquier navegador."""
    clave = manuales.rol_manual(request.user)
    if not clave:
        raise PermissionDenied
    return HttpResponse(manuales.html(clave))


@login_required
@xframe_options_sameorigin
def manual_pdf(request):
    """Entrega solo el PDF del rol del usuario; ?descargar=1 lo baja como archivo."""
    clave = manuales.rol_manual(request.user)
    if not clave:
        raise PermissionDenied
    ruta = manuales.ruta_pdf(clave)
    if not ruta.exists():
        raise Http404("El manual aún no se ha generado.")
    return FileResponse(ruta.open("rb"), content_type="application/pdf",
                        as_attachment=bool(request.GET.get("descargar")), filename=ruta.name)


def instructivo_pdf(request):
    """Instructivo de la persona controlada: público, porque ella no tiene cuenta."""
    ruta = manuales.ruta_pdf(manuales.INSTRUCTIVO)
    if not ruta.exists():
        raise Http404("El instructivo aún no se ha generado.")
    return FileResponse(ruta.open("rb"), content_type="application/pdf",
                        as_attachment=bool(request.GET.get("descargar")), filename=ruta.name)
