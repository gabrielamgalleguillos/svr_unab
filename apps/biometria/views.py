"""Vistas del enrolamiento.

- Públicas (/enrolamiento/<token>/): las usa la persona desde su celular, sin cuenta.
- Internas: generar el enlace, ver imágenes con auditoría y resolver revisiones manuales.
"""
import io
import logging

import qrcode
import qrcode.image.svg
from cryptography.fernet import InvalidToken
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from apps.core import cifrado, roles
from apps.core.middleware import ip_cliente
from apps.core.models import AccesoImagen
from apps.personas.models import PersonaControlada
from apps.verificacion import tokens
from apps.verificacion.models import InstanciaControl

from . import enrolamiento as reglas
from . import servicio
from .models import Enrolamiento, ImagenCifrada

logger = logging.getLogger(__name__)

# --- Públicas -------------------------------------------------------------------------

MENSAJES = {
    tokens.Estado.INEXISTENTE: "El enlace no es válido. Revise que lo haya copiado completo.",
    tokens.Estado.EXPIRADO: "El enlace expiró. Solicite uno nuevo a Carabineros.",
    tokens.Estado.USADO: "Este enlace ya fue utilizado.",
    tokens.Estado.BLOQUEADO: "Por seguridad el enlace está bloqueado unos minutos. "
                             "Intente nuevamente más tarde.",
}


def _clave_sesion(token):
    return f"enrolamiento_{token.pk}"


def _token_valido(request, valor):
    """Devuelve (token, respuesta_de_error)."""
    estado, token = tokens.resolver(request, valor)
    if estado is not tokens.Estado.VALIDO:
        return None, estado
    if token.instancia.tipo != InstanciaControl.Tipo.ENROLAMIENTO:
        return None, tokens.Estado.INEXISTENTE
    return token, None


def _error_json(estado):
    return JsonResponse({"error": MENSAJES[estado]}, status=403)


def _termino_en_esta_sesion(request, token) -> bool:
    return (token is not None and token.estado == token.Estado.USADO
            and request.session.get(_clave_sesion(token), {}).get("run_ok"))


def pagina(request, valor):
    if _termino_en_esta_sesion(request, tokens.buscar(valor)):
        # La misma persona recarga la página al terminar: no es una reutilización
        return render(request, "biometria/enlace_no_disponible.html",
                      {"mensaje": "Proceso completado. Gracias.", "completado": True})
    token, error = _token_valido(request, valor)
    if error:
        return render(request, "biometria/enlace_no_disponible.html",
                      {"mensaje": MENSAJES[error]}, status=410)
    sesion = request.session.get(_clave_sesion(token), {})
    enrolamiento = Enrolamiento.objects.filter(instancia=token.instancia).first()
    return render(request, "biometria/enrolamiento.html", {
        "valor": valor,
        "texto_consentimiento": reglas.texto_consentimiento(),
        "paso_inicial": ("consentimiento" if not enrolamiento
                         else "run" if not sesion.get("run_ok")
                         else "procesando" if enrolamiento.procesando else "cedula"),
    })


@require_POST
def aceptar_consentimiento(request, valor):
    token, error = _token_valido(request, valor)
    if error:
        return _error_json(error)
    if request.POST.get("acepto") != "1":
        return JsonResponse({"error": "Debe aceptar para continuar."}, status=400)
    reglas.iniciar(request, token)
    return JsonResponse({"ok": True})


@require_POST
def validar_run(request, valor):
    token, error = _token_valido(request, valor)
    if error:
        return _error_json(error)
    if not Enrolamiento.objects.filter(instancia=token.instancia).exists():
        return JsonResponse({"error": "Primero debe aceptar el consentimiento."}, status=400)
    correcto, restantes = tokens.verificar_run(request, token, request.POST.get("run", ""))
    if not correcto:
        if restantes == 0:
            return _error_json(tokens.Estado.BLOQUEADO)
        return JsonResponse({"error": f"El RUN no coincide. Le quedan {restantes} intento(s)."},
                            status=400)
    request.session[_clave_sesion(token)] = {"run_ok": True}
    return JsonResponse({"ok": True})


@require_POST
def subir_fotos(request, valor):
    token, error = _token_valido(request, valor)
    if error:
        return _error_json(error)
    if not request.session.get(_clave_sesion(token), {}).get("run_ok"):
        return JsonResponse({"error": "Primero debe ingresar su RUN."}, status=403)
    enrolamiento = get_object_or_404(Enrolamiento, instancia=token.instancia)
    if enrolamiento.procesando or enrolamiento.estado != Enrolamiento.Estado.EN_CURSO:
        return JsonResponse({"error": "Las fotos ya fueron recibidas."}, status=409)
    cedula, selfie = request.FILES.get("cedula"), request.FILES.get("selfie")
    if not cedula or not selfie:
        return JsonResponse({"error": "Faltan las fotos."}, status=400)
    try:
        reglas.recibir_fotos(enrolamiento, cedula.read(), selfie.read())
    except servicio.ImagenInvalida as e:
        return JsonResponse({"error": str(e)}, status=400)
    return JsonResponse({"estado": "PROCESANDO"})


@require_GET
def estado(request, valor):
    # Sin validar: al terminar el token queda «usado» y la persona igual debe ver el cierre
    token = tokens.buscar(valor)
    if token is None or not request.session.get(_clave_sesion(token), {}).get("run_ok"):
        return _error_json(tokens.Estado.INEXISTENTE)
    enrolamiento = get_object_or_404(Enrolamiento, instancia=token.instancia)
    return JsonResponse({"estado": reglas.estado_publico(enrolamiento)})


# --- Internas (administrador de casos) ------------------------------------------------

def _qr_svg(texto: str) -> str:
    imagen = qrcode.make(texto, image_factory=qrcode.image.svg.SvgPathImage, box_size=8)
    salida = io.BytesIO()
    imagen.save(salida)
    return salida.getvalue().decode()


@require_POST
@roles.rol_requerido(roles.ADMIN_CASOS)
def generar_enlace(request, persona_pk):
    persona = get_object_or_404(PersonaControlada, pk=persona_pk)
    if persona.estado == PersonaControlada.Estado.BAJA:
        raise PermissionDenied
    tokens.anular_activos(persona, InstanciaControl.Tipo.ENROLAMIENTO)
    _, valor = tokens.emitir(persona, InstanciaControl.Tipo.ENROLAMIENTO,
                             settings.ENROLAMIENTO_HORAS_VALIDEZ, request.user)
    url = request.build_absolute_uri(reverse("biometria:enrolamiento", args=[valor]))
    from apps.core import auditoria
    auditoria.registrar(request.user, "enlace_enrolamiento", persona, request=request)
    # El valor del token no se guarda: esta es la única vez que se muestra
    return render(request, "biometria/enlace_generado.html", {
        "persona": persona, "url": url, "qr": _qr_svg(url),
        "horas": settings.ENROLAMIENTO_HORAS_VALIDEZ,
        "es_local": request.get_host().split(":")[0] in ("localhost", "127.0.0.1"),
    })


@require_GET
@roles.rol_requerido(roles.ADMIN_CASOS, roles.CARABINEROS)  # Carabineros: revisión S3-06
def ver_imagen(request, pk):
    """Imagen biométrica descifrada; cada visualización queda auditada (Ley 21.719)."""
    if not request.user.has_perm("biometria.ver_imagen_biometrica"):
        raise PermissionDenied
    imagen = get_object_or_404(ImagenCifrada, pk=pk, eliminada_en__isnull=True)
    try:
        datos = cifrado.leer_cifrado(imagen.ruta_archivo, imagen.sha256)
    except FileNotFoundError:
        # El registro existe pero el archivo cifrado no: se informa sin romper la página
        logger.warning("Falta el archivo cifrado de la imagen %s", imagen.pk)
        raise Http404("La imagen no está disponible.")
    except (InvalidToken, ValueError):
        # No se pudo descifrar o el hash no coincide: posible alteración o clave distinta
        logger.error("La imagen %s no se pudo descifrar o no coincide con su hash", imagen.pk)
        raise Http404("La imagen no está disponible.")
    AccesoImagen.objects.create(usuario=request.user, imagen=imagen, ip=ip_cliente(request),
                                motivo=request.GET.get("motivo", "Revisión del enrolamiento")[:200])
    respuesta = HttpResponse(datos, content_type="image/jpeg")
    respuesta["Cache-Control"] = "no-store, private"
    return respuesta


@require_POST
@roles.rol_requerido(roles.ADMIN_CASOS)
def resolver_revision(request, pk):
    enrolamiento = get_object_or_404(Enrolamiento, pk=pk,
                                     estado=Enrolamiento.Estado.REVISION_MANUAL)
    motivo = request.POST.get("motivo", "").strip()
    decision = request.POST.get("decision")
    if not motivo or decision not in ("aprobar", "rechazar"):
        messages.error(request, "Indique la decisión y el motivo.")
    else:
        reglas.resolver_revision(enrolamiento, decision == "aprobar", motivo, request.user,
                                 request)
        messages.success(request, "Enrolamiento aprobado." if decision == "aprobar" else
                         "Enrolamiento rechazado: genere un nuevo enlace para repetirlo.")
    return redirect("personas:detalle", pk=enrolamiento.persona_id)
