"""QA-01: pruebas de integración de los cinco flujos, de punta a punta y por las pantallas.

Cada prueba recorre varios módulos como lo haría el piloto: alta (formulario o planilla Excel),
enlace de enrolamiento, enrolamiento, lanzamiento del control, notificación con la cadena de
canales, verificación, clasificación, listado priorizado, visita, revisión manual y baja.
Se simulan DeepFace, Nominatim, WhatsApp y SMS (sin configurar); el correo queda en memoria.
Todos los datos son ficticios.
"""
import io
import re
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from unittest import mock

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.biometria import enrolamiento as reglas_enrolamiento
from apps.biometria import servicio
from apps.biometria.models import Enrolamiento
from apps.core.models import Auditoria, RegistroAcceso
from apps.notificaciones.models import EnvioNotificacion
from apps.personas import geocodificacion, importacion
from apps.personas.models import MovimientoPersona, PersonaControlada
from apps.priorizacion import servicios as prio
from apps.priorizacion.models import Clasificacion, VisitaPresencial
from apps.verificacion import flujo, tareas, tokens
from apps.verificacion.models import EventoSeguridad, InstanciaControl

LAT, LON = Decimal("-33.444557"), Decimal("-70.650954")  # domicilio ficticio
UBICACION = geocodificacion.Ubicacion(latitud=LAT, longitud=LON, precision="ALTA",
                                      nombre="Calle ficticia 1058, Santiago", respuesta={})
RUN = "12.345.678-5"
FORMULARIO = {
    "run": RUN, "nombres": "Ana", "apellidos": "Ficticia Prueba",
    "telefono": "+56 9 1234 5678", "email": "ana@svr.test", "tipo_pena": "RECLUSION_NOCTURNA",
    "hora_inicio_control": "22:00", "hora_fin_control": "06:00", "canal_preferido": "WHATSAPP",
    "fecha_inicio_pena": "2026-11-01", "fecha_fin_pena": "2027-11-01",
    "direccion_texto": "Calle ficticia 1058", "comuna": "Santiago",
    "region": "Metropolitana", "radio_metros": "100",
}


def jpeg(color=(200, 150, 120), tamano=(400, 500)):
    salida = io.BytesIO()
    Image.new("RGB", tamano, color).save(salida, "JPEG")
    return salida.getvalue()


def resultado(coincide):
    return servicio.Resultado(coincide=coincide, distancia=0.2 if coincide else 0.7, umbral=0.4,
                              antispoofing_real=True, antispoofing_puntaje=0.9, duracion_ms=600,
                              version_deepface="0.0.103", detector_cedula="mtcnn")


@pytest.fixture(autouse=True)
def entorno(settings, tmp_path):
    """Sin WhatsApp ni SMS configurados: la cadena termina en el correo (en memoria).
    La cola de django-q2 se reemplaza por la ejecución inmediata de cada tarea."""
    settings.BIOMETRIA_ROOT = tmp_path
    settings.WHATSAPP_URL = ""
    settings.SMS_URL = ""
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    with mock.patch.object(geocodificacion, "geocodificar", return_value=UBICACION), \
         mock.patch.object(reglas_enrolamiento, "encolar",
                           side_effect=lambda e: reglas_enrolamiento.procesar(e.pk)), \
         mock.patch.object(flujo, "encolar", side_effect=lambda i: flujo.procesar(i.pk)), \
         mock.patch.object(tareas, "encolar_notificacion",
                           side_effect=lambda i: tareas.notificar(i.pk)), \
         mock.patch.object(importacion, "encolar",
                           side_effect=lambda lote: importacion.procesar_lote(lote.pk)):
        yield


@contextmanager
def deepface(*coincidencias):
    """Simula DeepFace: cada comparación devuelve el siguiente resultado de la lista."""
    with mock.patch.object(servicio, "comparar",
                           side_effect=[resultado(c) for c in coincidencias]):
        yield


def ingresar(usuario):
    cliente = Client()
    cliente.force_login(usuario)
    return cliente


# --- pasos de cada actor ----------------------------------------------------------------

def generar_enlace_de_enrolamiento(admin, persona) -> str:
    """El administrador genera el enlace; el valor del token solo existe en la respuesta (QR)."""
    emitidos = []

    def capturar(*args, **kwargs):
        token, valor = original(*args, **kwargs)
        emitidos.append(valor)
        return token, valor

    original = tokens.emitir
    with mock.patch.object(tokens, "emitir", side_effect=capturar):
        r = admin.post(reverse("biometria:generar_enlace", args=[persona.pk]))
    assert r.status_code == 200 and "<svg" in r.content.decode()
    return reverse("biometria:enrolamiento", args=[emitidos[-1]])


def enrolarse(celular, enlace, *coincidencias):
    """La persona enrola desde su celular: consentimiento, RUN, cédula y selfie."""
    assert celular.get(enlace).status_code == 200
    assert celular.post(enlace + "consentimiento/", {"acepto": "1"}).status_code == 200
    assert celular.post(enlace + "run/", {"run": RUN}).status_code == 200
    with deepface(*coincidencias):
        for _ in coincidencias:
            celular.post(enlace + "fotos/", {"cedula": io.BytesIO(jpeg(tamano=(2000, 1260))),
                                             "selfie": io.BytesIO(jpeg((90, 90, 90)))})
    return celular.get(enlace + "estado/").json()["estado"]


def lanzar_control(usuario, run=RUN) -> str:
    """Carabineros lanza un control a una persona; devuelve el enlace que llegó por correo."""
    r = usuario.post(reverse("verificacion:lanzar"), {"alcance": "una", "run": run, "comuna": ""})
    assert r.status_code == 302
    return enlace_del_ultimo_correo()


def enlace_del_ultimo_correo() -> str:
    valor = re.search(r"/verificar/([^/\s]+)/", mail.outbox[-1].body).group(1)
    return reverse("verificacion:verificar", args=[valor])


def verificar(celular, enlace, lat=LAT, lon=LON, coincidencias=(True,)):
    """La persona verifica: RUN, ubicación y selfie (con reintento si la primera no coincide)."""
    assert celular.get(enlace).status_code == 200
    assert celular.post(enlace + "run/", {"run": RUN}).status_code == 200
    r = celular.post(enlace + "ubicacion/", {"latitud": lat, "longitud": lon, "precision": 10})
    assert r.status_code == 200
    with deepface(*coincidencias):
        for _ in coincidencias:
            celular.post(enlace + "selfie/", {"selfie": io.BytesIO(jpeg())})
    return celular.get(enlace + "estado/").json()["estado"]


def fila_del_listado(persona):
    return next(f for f in prio.listado(timezone.localdate()) if f.persona == persona)


def registrar_visita(carabinero, persona, caso, resultado_visita):
    r = carabinero.post(reverse("priorizacion:visita_nueva", args=[persona.pk]), {
        "caso": caso.pk, "fecha_visita": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
        "resultado": resultado_visita, "observaciones": "Prueba de integración"})
    assert r.status_code == 302
    return VisitaPresencial.objects.latest("pk")


# --- flujos -----------------------------------------------------------------------------

def test_camino_feliz_alta_enrolamiento_verificacion_listado_visita_y_baja(admin_casos,
                                                                         carabinero):
    """Flujos 5, 1, 2, 3 y 4 en orden, para una persona que cumple."""
    admin, cabo = ingresar(admin_casos), ingresar(carabinero)

    # Flujo 5: alta manual con geocodificación y evidencia
    assert admin.post(reverse("personas:crear"), FORMULARIO).status_code == 302
    persona = PersonaControlada.objects.get()
    assert persona.estado == "PENDIENTE_ENROLAMIENTO"
    assert MovimientoPersona.objects.filter(persona=persona, tipo="ALTA_MANUAL").exists()

    # Flujo 1: enrolamiento desde el celular, aprobado a la primera
    enlace = generar_enlace_de_enrolamiento(admin, persona)
    assert enrolarse(Client(), enlace, True) == "LISTO"
    persona.refresh_from_db()
    e = Enrolamiento.objects.get(persona=persona)
    assert (persona.estado, e.estado, e.vigente) == ("ACTIVA", "APROBADO", True)
    assert persona.instancias.get(tipo="ENROLAMIENTO").estado == "COMPLETADA"

    # Flujo 2: el control llega por la cadena WhatsApp → SMS → correo
    celular = Client()
    enlace = lanzar_control(cabo)
    canales = list(EnvioNotificacion.objects.order_by("pk").values_list("canal", "estado"))
    assert [c for c, _ in canales] == ["WHATSAPP", "SMS", "CORREO"]
    assert [e for _, e in canales][:2] == ["FALLIDO", "FALLIDO"]
    assert verificar(celular, enlace) == "COMPLETADO"

    # Flujo 3: el motor de reglas lo deja como verificado y baja prioridad
    instancia = InstanciaControl.objects.exclude(tipo="ENROLAMIENTO").get(persona=persona)
    c = Clasificacion.objects.get(instancia=instancia)
    assert (c.resultado, c.prioridad, c.regla_codigo) == ("VERIFICADO", "BAJA", "R-OK-01")
    assert fila_del_listado(persona).clasificacion == c
    assert cabo.get(reverse("priorizacion:listado")).status_code == 200
    assert cabo.get(reverse("priorizacion:mapa")).status_code == 200
    assert cabo.get(reverse("priorizacion:indicadores")).status_code == 200

    # Recargar en el mismo celular no es alerta; abrirlo en otro dispositivo sí (R-SEG-01)
    assert celular.get(enlace).status_code == 200
    assert not EventoSeguridad.objects.filter(tipo="REUSO_TOKEN").exists()
    assert Client().get(enlace).status_code == 410
    c.refresh_from_db()
    assert (c.resultado, c.prioridad, c.regla_codigo) == ("ALERTA_SEGURIDAD", "ALTA", "R-SEG-01")

    # Flujo 4: solo Carabineros registra la visita presencial
    assert admin.get(reverse("priorizacion:visita_nueva", args=[persona.pk])).status_code == 403
    visita = registrar_visita(cabo, persona, c, "PRESENTE")
    assert (visita.funcionario, visita.clasificacion) == (carabinero, c)
    assert fila_del_listado(persona).visita == visita

    # Flujo 5: baja lógica; ya no recibe controles
    r = admin.post(reverse("personas:baja", args=[persona.pk]), {"motivo": "Cumplió la pena"})
    assert r.status_code == 302
    persona.refresh_from_db()
    assert persona.estado == "BAJA"
    antes = InstanciaControl.objects.count()
    cabo.post(reverse("verificacion:lanzar"), {"alcance": "todas", "comuna": ""})
    assert InstanciaControl.objects.count() == antes

    # Acceso general: cada acción queda registrada y auditada
    assert RegistroAcceso.objects.exists()
    acciones = set(Auditoria.objects.values_list("accion", flat=True))
    assert {"enlace_enrolamiento", "registrar_visita"} <= acciones


def test_importacion_excel_revision_de_enrolamiento_y_alerta_fuera_de_la_geocerca(
        admin_casos, carabinero):
    """Alta por planilla Excel, enrolamiento dudoso resuelto a mano y una persona que no está."""
    from openpyxl import Workbook
    admin, cabo = ingresar(admin_casos), ingresar(carabinero)

    # Flujo 5: planilla Excel con una fila válida
    libro = Workbook()
    libro.active.append(importacion.COLUMNAS)
    libro.active.append([RUN, "Ana", "Ficticia", "+56912345678", "ana@svr.test", "22:00",
                         "06:00", "01-11-2026", "01-11-2027", "WhatsApp",
                         "Calle ficticia 1058", "Santiago", "Metropolitana", 100])
    planilla = io.BytesIO()
    libro.save(planilla)
    r = admin.post(reverse("personas:importar"),
                   {"archivo": SimpleUploadedFile("personas.xlsx", planilla.getvalue())})
    assert r.status_code == 302
    persona = PersonaControlada.objects.get()
    assert MovimientoPersona.objects.filter(persona=persona).exists()

    # Flujo 1: dos selfies que no coinciden → revisión manual → el administrador aprueba
    enlace = generar_enlace_de_enrolamiento(admin, persona)
    assert enrolarse(Client(), enlace, False, False) == "LISTO"  # la persona no ve el motivo
    persona.refresh_from_db()
    assert persona.estado == "REVISION_MANUAL"
    e = Enrolamiento.objects.get(persona=persona)
    admin.post(reverse("biometria:revision", args=[e.pk]),
               {"decision": "aprobar", "motivo": "Cédula antigua; los rasgos coinciden"})
    persona.refresh_from_db()
    assert persona.estado == "ACTIVA"

    # Flujos 2 y 3: verifica a 667 m del domicilio → alerta de geocerca, prioridad alta
    enlace = lanzar_control(cabo)
    assert verificar(Client(), enlace, lat=LAT + Decimal("0.006")) == "COMPLETADO"
    c = Clasificacion.objects.get(instancia__persona=persona)
    assert (c.resultado, c.prioridad, c.regla_codigo) == ("ALERTA_GPS", "ALTA", "R-GEO-01")
    assert prio.listado(timezone.localdate())[0].persona == persona

    # Flujo 4: Carabineros va y no la encuentra
    visita = registrar_visita(cabo, persona, c, "AUSENTE")
    assert visita.resultado == "AUSENTE"


def test_control_sin_responder_y_revision_manual_de_la_verificacion(admin_casos, carabinero):
    """Una noche no responde (alerta de tiempo); otra noche la selfie falla dos veces y un
    funcionario confirma su identidad en la revisión manual (R-MAN-01)."""
    admin, cabo = ingresar(admin_casos), ingresar(carabinero)
    admin.post(reverse("personas:crear"), FORMULARIO)
    persona = PersonaControlada.objects.get()
    enrolarse(Client(), generar_enlace_de_enrolamiento(admin, persona), True)

    # Noche 1: recibe el enlace y no lo abre; al vencer la ventana queda ALERTA_TIEMPO
    lanzar_control(cabo)
    noche1 = InstanciaControl.objects.exclude(tipo="ENROLAMIENTO").get(persona=persona)
    InstanciaControl.objects.filter(pk=noche1.pk).update(
        ventana_fin=timezone.now() - timedelta(seconds=1))
    # Solo el cierre: revisar() completo crearía el control diario si la prueba corre entre 22:00 y 06:00
    tareas.cerrar_vencidas()
    noche1.refresh_from_db()
    assert noche1.estado == "EXPIRADA"
    assert (noche1.clasificacion.resultado, noche1.clasificacion.prioridad) == (
        "ALERTA_TIEMPO", "ALTA")

    # Noche 2: está en su domicilio, pero la selfie no coincide dos veces
    enlace = lanzar_control(cabo)
    assert verificar(Client(), enlace, coincidencias=(False, False)) == "COMPLETADO"
    c = Clasificacion.objects.exclude(instancia=noche1).get(instancia__persona=persona)
    assert (c.resultado, c.prioridad, c.regla_codigo) == ("ALERTA_BIOMETRIA", "MEDIA", "R-BIO-01")
    assert c in list(cabo.get(reverse("priorizacion:revisiones")).context["pendientes"])

    # Revisión manual: el funcionario confirma la identidad
    r = cabo.post(reverse("priorizacion:revision", args=[c.pk]),
                  {"decision": "confirmar", "motivo": "Foto oscura; los rasgos coinciden"})
    assert r.status_code == 302
    c.refresh_from_db()
    assert (c.resultado, c.regla_codigo, c.resultado_original) == (
        "VERIFICADO", "R-MAN-01", "ALERTA_BIOMETRIA")
    # El caso más grave del día sigue siendo el de la noche sin respuesta
    assert fila_del_listado(persona).clasificacion.resultado == "ALERTA_TIEMPO"
