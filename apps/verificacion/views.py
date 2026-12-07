"""Vistas de la verificación.

- Públicas (/verificar/<token>/): las usa la persona desde su celular, sin cuenta.
  Ninguna respuesta incluye el resultado, el puntaje ni la distancia (S2-05).
- Internas: lanzar controles y ver la bitácora de envíos.
"""
import math

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.biometria import servicio as biometria
from apps.core import auditoria, roles
from apps.core.middleware import ip_cliente
from apps.notificaciones import servicios as notificaciones
from apps.notificaciones.models import EnvioNotificacion

from . import flujo, servicios, tareas, tokens
from .forms import LanzarForm
from .models import InstanciaControl, IntentoVerificacion, MuestraAleatoria

# --- Públicas -------------------------------------------------------------------------

MENSAJES = {
    tokens.Estado.INEXISTENTE: "El enlace no es válido. Revise que lo haya copiado completo.",
    tokens.Estado.EXPIRADO: "El enlace expiró. Le enviaremos uno nuevo si aún está dentro "
                            "del horario.",
    tokens.Estado.USADO: "Este enlace ya fue utilizado. Cada enlace sirve una sola vez.",
    tokens.Estado.BLOQUEADO: "Por seguridad el enlace está bloqueado por 15 minutos.",
}
COMPLETADO = "Proceso completado. Gracias."


def _clave_sesion(token):
    return f"verificacion_{token.pk}"


def _termino_en_esta_sesion(request, token) -> bool:
    """La misma persona recarga la página al terminar: no es una reutilización."""
    return (token is not None and token.estado == token.Estado.USADO
            and request.session.get(_clave_sesion(token), {}).get("run_ok"))


def _token_valido(request, valor):
    """Devuelve (token, estado_de_error). Reutilizar un enlace genera ALERTA_SEGURIDAD (S2-06)."""
    if _termino_en_esta_sesion(request, tokens.buscar(valor)):
        return None, tokens.Estado.USADO
    estado, token = tokens.resolver(request, valor)
    if token is not None and token.instancia.tipo == InstanciaControl.Tipo.ENROLAMIENTO:
        return None, tokens.Estado.INEXISTENTE
    if estado is tokens.Estado.USADO:
        servicios.alerta_seguridad(token)
    if estado is not tokens.Estado.VALIDO:
        return None, estado
    return token, None


def _error_json(estado):
    return JsonResponse({"error": MENSAJES[estado]}, status=403)


def _intento_de_sesion(request, token) -> IntentoVerificacion | None:
    datos = request.session.get(_clave_sesion(token), {})
    if not datos.get("run_ok"):
        return None
    return token.intentos.filter(pk=datos.get("intento")).first()


@require_GET
def verificar(request, valor):
    if _termino_en_esta_sesion(request, tokens.buscar(valor)):
        return render(request, "biometria/enlace_no_disponible.html",
                      {"mensaje": COMPLETADO, "completado": True})
    token, error = _token_valido(request, valor)
    if error:
        return render(request, "biometria/enlace_no_disponible.html",
                      {"mensaje": MENSAJES[error]}, status=410)
    intento = _intento_de_sesion(request, token)
    if intento is None:
        paso = "run"
    elif intento.procesando:
        paso = "procesando"
    else:
        paso = "ubicacion" if intento.latitud is None else "selfie"
    return render(request, "verificacion/verificar.html", {"valor": valor, "paso_inicial": paso})


@require_POST
def validar_run(request, valor):
    token, error = _token_valido(request, valor)
    if error:
        return _error_json(error)
    run = request.POST.get("run", "")
    if not tokens.run_bien_escrito(run):
        return JsonResponse({"error": tokens.RUN_MAL_ESCRITO}, status=400)
    correcto, restantes = tokens.verificar_run(request, token, run)
    if not correcto:
        if restantes == 0:
            return _error_json(tokens.Estado.BLOQUEADO)
        return JsonResponse({"error": tokens.mensaje_run_incorrecto(restantes)}, status=400)
    intento = token.intentos.first() or IntentoVerificacion.objects.create(
        token=token, run_ok=True, ip=ip_cliente(request),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:400])
    instancia = token.instancia
    if instancia.estado == InstanciaControl.Estado.PENDIENTE:
        instancia.estado = InstanciaControl.Estado.EN_CURSO
        instancia.save(update_fields=["estado"])
    request.session[_clave_sesion(token)] = {"run_ok": True, "intento": intento.pk}
    biometria.encolar_precalentamiento()  # el modelo se carga mientras comparte la ubicación
    paso = "ubicacion" if intento.latitud is None else "selfie"
    return JsonResponse({"paso": "procesando" if intento.procesando else paso})


def _numero(texto, minimo, maximo) -> float | None:
    try:
        valor = float(texto)
    except (TypeError, ValueError):
        return None
    return valor if math.isfinite(valor) and minimo <= valor <= maximo else None


@require_POST
def ubicacion(request, valor):
    token, error = _token_valido(request, valor)
    if error:
        return _error_json(error)
    intento = _intento_de_sesion(request, token)
    if intento is None:
        return JsonResponse({"error": "Primero debe ingresar su RUN."}, status=403)
    if intento.latitud is not None:
        return JsonResponse({"error": "La ubicación ya fue recibida."}, status=409)
    latitud = _numero(request.POST.get("latitud"), -90, 90)
    longitud = _numero(request.POST.get("longitud"), -180, 180)
    precision = _numero(request.POST.get("precision"), 0, 1_000_000)
    if latitud is None or longitud is None or precision is None:
        return JsonResponse({"error": "No pudimos leer su ubicación. Intente nuevamente."},
                            status=400)
    servicios.registrar_ubicacion(intento, latitud, longitud, precision)
    return JsonResponse({"ok": True})


@require_POST
def selfie(request, valor):
    token, error = _token_valido(request, valor)
    if error:
        return _error_json(error)
    intento = _intento_de_sesion(request, token)
    if intento is None:
        return JsonResponse({"error": "Primero debe ingresar su RUN."}, status=403)
    if intento.latitud is None:
        return JsonResponse({"error": "Primero debe compartir su ubicación."}, status=400)
    if intento.procesando:
        return JsonResponse({"error": "La foto ya fue recibida."}, status=409)
    archivo = request.FILES.get("selfie")
    if not archivo:
        return JsonResponse({"error": "Falta la foto."}, status=400)
    try:
        flujo.recibir_selfie(intento, archivo.read())
    except biometria.ImagenInvalida as e:
        return JsonResponse({"error": str(e)}, status=400)
    return JsonResponse({"estado": "PROCESANDO"})


@require_GET
def estado(request, valor):
    # Sin validar: al terminar el token queda «usado» y la persona igual debe ver el cierre
    token = tokens.buscar(valor)
    intento = _intento_de_sesion(request, token) if token else None
    if intento is None:
        return _error_json(tokens.Estado.INEXISTENTE)
    return JsonResponse({"estado": flujo.estado_publico(intento)})


# --- Internas -------------------------------------------------------------------------

AMBOS_ROLES = (roles.ADMIN_CASOS, roles.CARABINEROS)


def _sin_control_abierto(personas):
    """Excluye a quienes ya tienen un control en curso: no reciben dos enlaces a la vez."""
    ahora = timezone.now()
    return personas.exclude(instancias__in=InstanciaControl.objects.filter(
        estado__in=servicios.ABIERTAS, ventana_fin__gt=ahora).exclude(
        tipo=InstanciaControl.Tipo.ENROLAMIENTO))


def _lanzar(form, usuario) -> tuple[list[InstanciaControl], str]:
    """Crea las instancias según el alcance. Devuelve (instancias, texto para la confirmación)."""
    alcance = form.cleaned_data["alcance"]
    comuna = form.cleaned_data["comuna"]
    personas = servicios.elegibles()
    if comuna:
        personas = personas.filter(domicilios__vigente=True, domicilios__comuna=comuna)
    candidatas = _sin_control_abierto(personas).distinct()
    if alcance == LanzarForm.UNA:
        persona = form.persona
        if not candidatas.filter(pk=persona.pk).exists():
            return [], "Esa persona ya tiene un control en curso o no está activa."
        return ([servicios.crear_instancia(persona, InstanciaControl.Tipo.MANUAL, usuario)],
                f"Control enviado a {persona.nombre_completo}.")
    if alcance == LanzarForm.TODAS:
        creadas = [servicios.crear_instancia(p, InstanciaControl.Tipo.MANUAL, usuario)
                   for p in candidatas]
        return creadas, f"Control enviado a {len(creadas)} persona(s)."
    muestra = servicios.crear_muestra(usuario, list(candidatas), form.cleaned_data["tamano"],
                                      {"comuna": comuna})
    creadas = list(muestra.instancias.all())
    return creadas, f"Muestra #{muestra.pk} enviada a {len(creadas)} persona(s) al azar."


@require_http_methods(["GET", "POST"])
@roles.rol_requerido(*AMBOS_ROLES)
def lanzar(request):
    form = LanzarForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        creadas, texto = _lanzar(form, request.user)
        for instancia in creadas:
            auditoria.registrar(request.user, "lanzar_verificacion", instancia,
                                {"tipo": instancia.tipo, "muestra": instancia.muestra_id}, request)
            tareas.encolar_notificacion(instancia)
        if creadas:
            messages.success(request, texto)
            return redirect("verificacion:envios")
        messages.warning(request, texto if form.cleaned_data["alcance"] == LanzarForm.UNA
                         else "No hay personas disponibles para ese criterio.")
    return render(request, "verificacion/lanzar.html", {
        "form": form,
        "total": servicios.elegibles().count(),
        "muestras": MuestraAleatoria.objects.order_by("-creado_en")[:5],
    })


@require_GET
@roles.rol_requerido(*AMBOS_ROLES)
def envios(request):
    """Bitácora de envíos y tasa de entrega (S2-10), de hoy o de todo el período."""
    todo = request.GET.get("periodo") == "todo"
    instancias = InstanciaControl.objects.exclude(tipo=InstanciaControl.Tipo.ENROLAMIENTO)
    if not todo:
        inicio = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
        instancias = instancias.filter(ventana_inicio__gte=inicio)
    metricas = notificaciones.tasa_entrega(instancias)
    intentos = EnvioNotificacion.objects.filter(instancia__in=instancias).count()
    pagina = Paginator(instancias.filter(envios__isnull=False).distinct().select_related("persona")
                       .prefetch_related(Prefetch(  # en el orden en que se intentaron
                           "envios", EnvioNotificacion.objects.order_by("pk")))
                       .order_by("-ventana_inicio"), 50).get_page(
        request.GET.get("pagina"))
    return render(request, "verificacion/envios.html", {
        **metricas, "todo": todo, "intentos": intentos, "pagina": pagina,
        "url_todo": reverse("verificacion:envios") + "?periodo=todo",
    })
