from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.core import roles

from . import geocodificacion, servicios
from .forms import BajaForm, DomicilioForm, PersonaForm
from .models import PersonaControlada

TODOS = (roles.ADMIN_CASOS, roles.CARABINEROS)


@roles.rol_requerido(*TODOS)
def lista(request):
    personas = PersonaControlada.objects.prefetch_related("domicilios")
    q = request.GET.get("q", "").strip()
    if q:
        rut = q.replace(".", "").upper()
        personas = personas.filter(Q(rut__icontains=rut) | Q(nombres__icontains=q)
                                   | Q(apellidos__icontains=q))
    estado = request.GET.get("estado", "")
    if estado in PersonaControlada.Estado.values:
        personas = personas.filter(estado=estado)
    else:
        personas = personas.exclude(estado=PersonaControlada.Estado.BAJA)
    tipo = request.GET.get("tipo", "")
    if tipo in PersonaControlada.TipoPena.values:
        personas = personas.filter(tipo_pena=tipo)
    pagina = Paginator(personas, 25).get_page(request.GET.get("pagina"))
    return render(request, "personas/lista.html", {
        "pagina": pagina, "q": q, "estado": estado, "tipo": tipo,
        "estados": PersonaControlada.Estado.choices, "tipos": PersonaControlada.TipoPena.choices,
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
    return render(request, "personas/detalle.html", {
        "persona": persona, "domicilio": domicilio, "mapa": mapa,
        "movimientos": persona.movimientos.select_related("usuario")[:20],
        "form_baja": BajaForm(),
    })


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
