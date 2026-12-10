"""Panel de priorización para Carabineros (OE3, Sprint 3).

Todas las vistas son solo para el rol Funcionario de Carabineros (D14); el superusuario
también entra porque `tiene_rol` lo deja pasar.
"""
import csv
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from apps.biometria.models import Comparacion, ImagenCifrada
from apps.core import auditoria, roles
from apps.personas.models import PersonaControlada
from apps.verificacion.models import IntentoVerificacion

from . import reglas, servicios
from .forms import FiltroForm, RevisionForm, VisitaForm
from .models import Clasificacion, VisitaPresencial

solo_carabineros = roles.rol_requerido(roles.CARABINEROS)
# El administrador de casos consulta todo y decide la revisión manual, pero no registra visitas
ambos_roles = roles.rol_requerido(roles.CARABINEROS, roles.ADMIN_CASOS)
DIAS_INDICADORES = (7, 14, 30)


def _filtros(request):
    form = FiltroForm(request.GET or None)
    return form, form.valores()


@require_GET
@ambos_roles
def listado(request):
    form, f = _filtros(request)
    filas = servicios.listado(f["fecha"], f["comuna"], f["prioridad"])
    return render(request, "priorizacion/listado.html", {
        "form": form, "filtros": f, "filas": filas,
        "conteo": servicios.conteo(servicios.listado(f["fecha"], f["comuna"])),
        "consulta": request.GET.urlencode(),
        "es_hoy": f["fecha"] == timezone.localdate(),
    })


def _celda(valor) -> str:
    """Evita que Excel interprete una celda como fórmula (inyección CSV)."""
    texto = "" if valor is None else str(valor)
    return "'" + texto if texto[:1] in ("=", "+", "-", "@") else texto


@require_GET
@ambos_roles
def exportar(request):
    """Listado priorizado en CSV para trabajar sin conexión (S3-07). Queda auditado."""
    _, f = _filtros(request)
    filas = servicios.listado(f["fecha"], f["comuna"], f["prioridad"])
    auditoria.registrar(request.user, "exportar_listado", request.user,
                        {"fecha": f["fecha"].isoformat(), "comuna": f["comuna"],
                         "prioridad": f["prioridad"], "filas": len(filas)}, request)
    respuesta = HttpResponse(content_type="text/csv; charset=utf-8")
    respuesta["Content-Disposition"] = (
        f'attachment; filename="listado_priorizado_{f["fecha"]:%Y-%m-%d}.csv"')
    respuesta["Cache-Control"] = "no-store, private"
    respuesta.write("﻿")  # para que Excel reconozca los tildes
    escritor = csv.writer(respuesta, delimiter=";")
    escritor.writerow(["Prioridad", "RUN", "Nombre", "Comuna", "Dirección", "Resultado",
                       "Regla", "Descripción de la regla", "Distancia (m)", "Precisión GPS (m)",
                       "Hora de la verificación", "Visita registrada"])
    for fila in filas:
        c, i = fila.clasificacion, fila.intento
        escritor.writerow([_celda(v) for v in [
            fila.prioridad.capitalize(), fila.persona.run_formateado, fila.persona.nombre_completo,
            fila.domicilio.comuna if fila.domicilio else "",
            fila.domicilio.direccion_texto if fila.domicilio else "",
            c.get_resultado_display() if c else "Pendiente", c.regla_codigo if c else "",
            fila.regla_texto,
            round(i.distancia_metros) if i and i.distancia_metros is not None else "",
            round(i.precision_metros) if i and i.precision_metros is not None else "",
            fila.hora.strftime("%d-%m-%Y %H:%M") if fila.hora else "",
            fila.visita.get_resultado_display() if fila.visita else "",
        ]])
    return respuesta


@require_GET
@ambos_roles
def mapa(request):
    form, f = _filtros(request)
    filas = servicios.listado(f["fecha"], f["comuna"], f["prioridad"])
    return render(request, "priorizacion/mapa.html", {
        "form": form, "filtros": f, "filas": filas, "conteo": servicios.conteo(filas),
        "puntos": servicios.datos_mapa(filas, f["fecha"]), "consulta": request.GET.urlencode(),
    })


# --- Visitas presenciales (S3-04) ------------------------------------------------------

@require_GET
@ambos_roles
def visitas(request):
    desde = timezone.now() - timedelta(days=30)
    lista = (VisitaPresencial.objects.filter(fecha_visita__gte=desde)
             .select_related("persona", "funcionario", "clasificacion"))
    return render(request, "priorizacion/visitas.html", {"visitas": lista})


def _caso(persona, clasificacion_pk):
    """La clasificación que origina la visita, si es de esa persona."""
    if not clasificacion_pk or not str(clasificacion_pk).isdigit():
        return None
    return (Clasificacion.objects.select_related("instancia")
            .filter(pk=clasificacion_pk, instancia__persona=persona).first())


MOTIVO_IMAGEN_VISITA = "Identificación de la persona en la visita presencial"


def _identificacion(request, persona, caso):
    """Fotos y ubicación para reconocer a la persona en la visita.

    - Fotos: la selfie del enrolamiento vigente y las selfies de la verificación del caso
      (o de la última verificación). Se cargan solo al pedirlas y cada vista queda auditada.
    - Ubicación: el domicilio con su geocerca y el punto desde donde verificó.
    """
    intento = None
    if caso and str(caso.detalle.get("intento", "")).isdigit():
        intento = IntentoVerificacion.objects.filter(
            pk=caso.detalle["intento"], token__instancia__persona=persona).first()
    if intento is None:
        intento = (IntentoVerificacion.objects
                   .filter(token__instancia__persona=persona, latitud__isnull=False)
                   .order_by("-iniciado_en").first())
    ver_fotos = request.user.has_perm("biometria.ver_imagen_biometrica")
    referencia = selfies = None
    if ver_fotos:
        referencia = (ImagenCifrada.objects
                      .filter(enrolamiento__persona=persona, enrolamiento__vigente=True,
                              tipo=ImagenCifrada.Tipo.SELFIE_ENROLAMIENTO,
                              eliminada_en__isnull=True)
                      .order_by("-creado_en").first())
        selfies = (list(ImagenCifrada.objects.filter(
            intento=intento, tipo=ImagenCifrada.Tipo.SELFIE_VERIFICACION,
            eliminada_en__isnull=True).order_by("creado_en")) if intento else [])
    domicilio = persona.domicilio_vigente
    mapa = {
        "domicilio": ({"lat": float(domicilio.latitud), "lon": float(domicilio.longitud),
                       "radio": domicilio.radio_metros,
                       "texto": f"{domicilio.direccion_texto}, {domicilio.comuna}"}
                      if domicilio else None),
        "verificacion": ({"lat": float(intento.latitud), "lon": float(intento.longitud),
                          "precision": intento.precision_metros,
                          "hora": timezone.localtime(intento.iniciado_en).strftime("%d-%m-%Y %H:%M")}
                         if intento and intento.latitud is not None else None),
    }
    return {"ver_fotos": ver_fotos, "referencia": referencia, "selfies": selfies,
            "intento": intento, "mapa_identificacion": mapa,
            "motivo_imagen": MOTIVO_IMAGEN_VISITA}


@require_http_methods(["GET", "POST"])
@solo_carabineros
def visita_nueva(request, persona_pk):
    persona = get_object_or_404(PersonaControlada, pk=persona_pk)
    caso = _caso(persona, request.GET.get("caso") or request.POST.get("caso"))
    form = VisitaForm(request.POST or None,
                      initial={"fecha_visita": timezone.localtime().replace(second=0,
                                                                            microsecond=0)})
    if request.method == "POST" and form.is_valid():
        visita = form.save(commit=False)
        visita.persona, visita.clasificacion, visita.funcionario = persona, caso, request.user
        visita.save()
        auditoria.registrar(request.user, "registrar_visita", visita,
                            {"resultado": visita.resultado,
                             "clasificacion": caso.pk if caso else None}, request)
        messages.success(request, f"Visita a {persona.nombre_completo} registrada.")
        return redirect("priorizacion:visitas")
    return render(request, "priorizacion/visita.html", {
        "form": form, "persona": persona, "caso": caso,
        "regla_texto": reglas.DESCRIPCION.get(caso.regla_codigo, "") if caso else "",
        **_identificacion(request, persona, caso),
    })


@require_http_methods(["GET", "POST"])
@solo_carabineros
def visita_editar(request, pk):
    visita = get_object_or_404(VisitaPresencial.objects.select_related("persona"), pk=pk)
    if visita.funcionario_id != request.user.pk:
        raise PermissionDenied  # nadie edita la visita de otro funcionario
    antes = {"fecha_visita": visita.fecha_visita.isoformat(), "resultado": visita.resultado,
             "observaciones": visita.observaciones}
    form = VisitaForm(request.POST or None, instance=visita)
    if request.method == "POST" and form.is_valid():
        form.save()
        auditoria.registrar(request.user, "editar_visita", visita, {"antes": antes}, request)
        messages.success(request, "Visita actualizada.")
        return redirect("priorizacion:visitas")
    caso = visita.clasificacion
    return render(request, "priorizacion/visita.html", {
        "form": form, "persona": visita.persona, "caso": caso, "visita": visita,
        "regla_texto": reglas.DESCRIPCION.get(caso.regla_codigo, "") if caso else "",
        **_identificacion(request, visita.persona, caso),
    })


# --- Revisión manual (S3-06) -----------------------------------------------------------

def _pendientes_de_revision():
    return (Clasificacion.objects
            .filter(resultado__in=[Clasificacion.Resultado.ALERTA_BIOMETRIA,
                                   Clasificacion.Resultado.ALERTA_GPS_BIOMETRIA],
                    reclasificada_por__isnull=True)
            .select_related("instancia__persona").order_by("-creado_en"))


@require_GET
@ambos_roles
def revisiones(request):
    resueltas = (Clasificacion.objects.filter(reclasificada_por__isnull=False)
                 .select_related("instancia__persona", "reclasificada_por")
                 .order_by("-reclasificada_en")[:20])
    return render(request, "priorizacion/revisiones.html", {
        "pendientes": _pendientes_de_revision(), "resueltas": resueltas})


@require_http_methods(["GET", "POST"])
@ambos_roles
def revision(request, pk):
    clasificacion = get_object_or_404(
        Clasificacion.objects.select_related("instancia__persona", "reclasificada_por"), pk=pk)
    intento_pk = clasificacion.detalle.get("intento")
    selfies = ImagenCifrada.objects.filter(
        intento_id=intento_pk, tipo=ImagenCifrada.Tipo.SELFIE_VERIFICACION,
        eliminada_en__isnull=True).order_by("creado_en") if intento_pk else []
    comparaciones = (list(Comparacion.objects.filter(imagen_sonda__in=selfies)
                          .select_related("imagen_referencia").order_by("creado_en"))
                     if intento_pk else [])
    referencia = comparaciones[0].imagen_referencia if comparaciones else None
    pendiente = not clasificacion.reclasificada_por_id and clasificacion.resultado in (
        Clasificacion.Resultado.ALERTA_BIOMETRIA, Clasificacion.Resultado.ALERTA_GPS_BIOMETRIA)

    form = RevisionForm(request.POST or None)
    if request.method == "POST":
        if not pendiente:
            messages.error(request, "Este caso ya fue revisado.")
            return redirect("priorizacion:revision", pk=pk)
        if form.is_valid():
            confirmar = form.cleaned_data["decision"] == RevisionForm.CONFIRMAR
            reglas.reclasificar(clasificacion, confirmar, form.cleaned_data["motivo"],
                                request.user)
            clasificacion.refresh_from_db()
            auditoria.registrar(request.user, "revision_verificacion", clasificacion, {
                "decision": form.cleaned_data["decision"],
                "resultado_original": clasificacion.resultado_original,
                "regla_original": clasificacion.regla_original,
                "resultado_nuevo": clasificacion.resultado}, request)
            messages.success(request, "Identidad confirmada: el caso se reclasificó."
                             if confirmar else "Se mantiene la alerta: el caso sigue para visita.")
            return redirect("priorizacion:revisiones")
    motivo = "Revisión manual de la verificación"
    return render(request, "priorizacion/revision.html", {
        "c": clasificacion, "persona": clasificacion.instancia.persona,
        "detalle": clasificacion.detalle, "selfies": selfies, "referencia": referencia,
        "comparaciones": comparaciones, "pendiente": pendiente, "form": form,
        "motivo_imagen": motivo,
        "regla_texto": reglas.DESCRIPCION.get(clasificacion.regla_codigo, ""),
        "regla_original_texto": reglas.DESCRIPCION.get(clasificacion.regla_original, ""),
    })


# --- Indicadores (S3-05) ---------------------------------------------------------------

@require_GET
@ambos_roles
def indicadores(request):
    dias = request.GET.get("dias", "14")
    dias = int(dias) if dias.isdigit() and int(dias) in DIAS_INDICADORES else 14
    datos = servicios.indicadores(timezone.localdate(), dias)
    return render(request, "priorizacion/indicadores.html", {
        **datos, "opciones_dias": DIAS_INDICADORES,
        "url_base": reverse("priorizacion:indicadores")})
