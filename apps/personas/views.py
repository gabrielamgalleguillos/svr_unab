from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.biometria.models import Comparacion
from apps.core import roles

from . import geocodificacion, importacion, servicios
from .forms import BajaForm, DomicilioForm, PersonaForm
from .models import LoteImportacion, PersonaControlada

TODOS = (roles.ADMIN_CASOS, roles.CARABINEROS)


@roles.rol_requerido(*TODOS)
def lista(request):
    personas = PersonaControlada.objects.prefetch_related("domicilios")
    q = request.GET.get("q", "").strip()
    if q:
        run = q.replace(".", "").upper()
        personas = personas.filter(Q(run__icontains=run) | Q(nombres__icontains=q)
                                   | Q(apellidos__icontains=q))
    estado = request.GET.get("estado", "")
    if estado in PersonaControlada.Estado.values:
        personas = personas.filter(estado=estado)
    else:
        personas = personas.exclude(estado=PersonaControlada.Estado.BAJA)
    pagina = Paginator(personas, 25).get_page(request.GET.get("pagina"))
    return render(request, "personas/lista.html", {
        "pagina": pagina, "q": q, "estado": estado,
        "estados": PersonaControlada.Estado.choices,
    })


def _guardar(request, persona, form, form_domicilio, accion):
    try:
        if accion == "alta":
            servicios.dar_de_alta(form.save(commit=False), form_domicilio.cleaned_data,
                                  request.user, request=request)
        else:
            servicios.editar(form.save(commit=False), form.changed_data,
                             form_domicilio.cleaned_data, request.user, request=request)
    except servicios.ErrorGeocodificacion as error:
        form_domicilio.add_error(None, str(error))
        return None
    return form.instance


@roles.rol_requerido(roles.ADMIN_CASOS)
def crear(request):
    form = PersonaForm(request.POST or None)
    form_domicilio = DomicilioForm(request.POST or None)
    if request.method == "POST" and form.is_valid() and form_domicilio.is_valid():
        persona = _guardar(request, None, form, form_domicilio, "alta")
        if persona:
            messages.success(request, f"{persona.nombre_completo} quedó registrada. "
                                      "Ahora puede generar su enlace de enrolamiento.")
            return redirect("personas:detalle", pk=persona.pk)
    return render(request, "personas/formulario.html",
                  {"form": form, "form_domicilio": form_domicilio, "titulo": "Agregar persona"})


@roles.rol_requerido(roles.ADMIN_CASOS)
def editar(request, pk):
    persona = get_object_or_404(PersonaControlada, pk=pk)
    if persona.estado == PersonaControlada.Estado.BAJA:
        messages.error(request, "No se puede editar a una persona dada de baja.")
        return redirect("personas:detalle", pk=pk)
    form = PersonaForm(request.POST or None, instance=persona)
    form_domicilio = (DomicilioForm(request.POST) if request.method == "POST"
                      else DomicilioForm.desde_domicilio(persona.domicilio_vigente))
    if request.method == "POST" and form.is_valid() and form_domicilio.is_valid():
        if _guardar(request, persona, form, form_domicilio, "edicion"):
            messages.success(request, "Cambios guardados.")
            return redirect("personas:detalle", pk=pk)
    return render(request, "personas/formulario.html",
                  {"form": form, "form_domicilio": form_domicilio, "persona": persona,
                   "titulo": f"Editar · {persona.nombre_completo}"})


@roles.rol_requerido(*TODOS)
def detalle(request, pk):
    persona = get_object_or_404(PersonaControlada, pk=pk)
    domicilio = persona.domicilio_vigente
    mapa = None
    if domicilio:
        mapa = {"lat": float(domicilio.latitud), "lon": float(domicilio.longitud),
                "radio": domicilio.radio_metros}
    contexto = {
        "persona": persona, "domicilio": domicilio, "mapa": mapa,
        "movimientos": persona.movimientos.select_related("usuario")[:20],
        "form_baja": BajaForm(),
    }
    if roles.tiene_rol(request.user, roles.ADMIN_CASOS):
        enrolamiento = persona.enrolamientos.order_by("-iniciado_en").first()
        contexto["enrolamiento"] = enrolamiento
        if enrolamiento:
            contexto["imagenes"] = enrolamiento.imagenes.filter(eliminada_en__isnull=True)
            contexto["comparaciones"] = Comparacion.objects.filter(
                imagen_sonda__enrolamiento=enrolamiento).order_by("creado_en")
    return render(request, "personas/detalle.html", contexto)


@require_POST
@roles.rol_requerido(roles.ADMIN_CASOS)
def baja(request, pk):
    persona = get_object_or_404(PersonaControlada, pk=pk)
    form = BajaForm(request.POST)
    if persona.estado == PersonaControlada.Estado.BAJA:
        messages.error(request, "La persona ya estaba dada de baja.")
    elif form.is_valid():
        servicios.dar_de_baja(persona, form.cleaned_data["motivo"], request.user, request=request)
        messages.success(request, f"{persona.nombre_completo} fue dada de baja.")
    else:
        messages.error(request, "Debe indicar el motivo de la baja.")
    return redirect("personas:detalle", pk=pk)


@roles.rol_requerido(roles.ADMIN_CASOS)
def importar(request):
    if request.method == "POST":
        archivo = request.FILES.get("archivo")
        if archivo is None or not archivo.name.lower().endswith(".xlsx"):
            messages.error(request, "Seleccione una planilla Excel (.xlsx).")
        else:
            try:
                lote = importacion.crear_lote(archivo.name, archivo.read(), request.user)
            except importacion.ErrorArchivo as error:
                messages.error(request, str(error))
            else:
                if lote.filas_pendientes:
                    importacion.encolar(lote)
                return redirect("personas:lote", pk=lote.pk)
    lotes = LoteImportacion.objects.filter(usuario=request.user)[:10]
    return render(request, "personas/importar.html",
                  {"lotes": lotes, "columnas": importacion.COLUMNAS,
                   "max_filas": importacion.MAX_FILAS})


@require_GET
@roles.rol_requerido(roles.ADMIN_CASOS)
def plantilla(request):
    respuesta = HttpResponse(
        importacion.plantilla_excel(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    respuesta["Content-Disposition"] = 'attachment; filename="plantilla_personas.xlsx"'
    return respuesta


@roles.rol_requerido(roles.ADMIN_CASOS)
def lote(request, pk):
    lote = get_object_or_404(LoteImportacion, pk=pk)
    return render(request, "personas/lote.html", {"lote": lote})


@require_GET
@roles.rol_requerido(roles.ADMIN_CASOS)
def lote_estado(request, pk):
    """Consultado cada 2 segundos por la pantalla de progreso."""
    lote = get_object_or_404(LoteImportacion, pk=pk)
    return JsonResponse({"estado": lote.estado, "total": lote.total_filas,
                         "aceptadas": lote.aceptadas, "rechazadas": lote.rechazadas,
                         "porcentaje": lote.porcentaje})


@require_GET
@roles.rol_requerido(roles.ADMIN_CASOS)
def sugerencias(request):
    """Sugerencias de dirección mientras se escribe (formulario de personas)."""
    sugerencias = geocodificacion.sugerir(request.GET.get("q", ""))
    if sugerencias is None:
        return JsonResponse({"sugerencias": [], "disponible": False})
    return JsonResponse({"sugerencias": sugerencias})


@require_GET
@roles.rol_requerido(roles.ADMIN_CASOS)
def geocodificar(request):
    """Usado por el mapa del formulario para ubicar la dirección antes de guardar."""
    direccion = request.GET.get("direccion", "").strip()
    comuna = request.GET.get("comuna", "").strip()
    if not direccion or not comuna:
        return JsonResponse({"error": "Ingrese dirección y comuna."}, status=400)
    ubicacion = geocodificacion.geocodificar(direccion, comuna, request.GET.get("region", ""))
    if ubicacion is None:
        return JsonResponse({"error": "No se encontró la dirección. "
                                      "Haga clic en el mapa para marcarla."}, status=404)
    return JsonResponse({"lat": float(ubicacion.latitud), "lon": float(ubicacion.longitud),
                         "precision": ubicacion.precision, "nombre": ubicacion.nombre})
