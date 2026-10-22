from decimal import Decimal
from unittest import mock

import pytest
from django.urls import reverse

from apps.core.models import Auditoria
from apps.personas import geocodificacion
from apps.personas.models import Domicilio, MovimientoPersona, PersonaControlada

UBICACION = geocodificacion.Ubicacion(
    latitud=Decimal("-33.444557"), longitud=Decimal("-70.650954"), precision="ALTA",
    nombre="Av. Libertador Bernardo O'Higgins 1058, Santiago", respuesta={"place_id": 1})

DATOS_FORM = {
    "rut": "12.345.678-5", "nombres": "Ana", "apellidos": "Ficticia Prueba",
    "telefono": "+56 9 1234 5678", "email": "", "tipo_pena": "RECLUSION_NOCTURNA",
    "hora_inicio_control": "22:00", "hora_fin_control": "06:00", "canal_preferido": "WHATSAPP",
    "fecha_inicio_pena": "2026-11-01", "fecha_fin_pena": "2027-11-01",
    "direccion_texto": "Av. Libertador Bernardo O'Higgins 1058", "comuna": "Santiago",
    "region": "Metropolitana", "radio_metros": "100",
}


@pytest.fixture
def nominatim():
    with mock.patch.object(geocodificacion, "geocodificar", return_value=UBICACION) as m:
        yield m


def test_carabineros_no_puede_crear(client, carabinero):
    client.force_login(carabinero)
    assert client.get(reverse("personas:crear")).status_code == 403
    assert client.get(reverse("personas:lista")).status_code == 200


def test_alta_geocodifica_una_vez_y_deja_evidencia(client, admin_casos, nominatim):
    client.force_login(admin_casos)
    respuesta = client.post(reverse("personas:crear"), DATOS_FORM)
    persona = PersonaControlada.objects.get()
    assert respuesta.status_code == 302
    assert persona.rut == "12345678-5"
    assert persona.telefono == "+56912345678"
    assert persona.creado_por == admin_casos
    domicilio = persona.domicilio_vigente
    assert domicilio.latitud == UBICACION.latitud
    assert domicilio.fuente_geocodificacion == "NOMINATIM"
    assert domicilio.respuesta_nominatim == {"place_id": 1}
    nominatim.assert_called_once()
    assert MovimientoPersona.objects.get().tipo == "ALTA_MANUAL"
    assert Auditoria.objects.filter(accion="alta", usuario=admin_casos).exists()


def test_alta_con_punto_marcado_en_mapa_no_llama_a_nominatim(client, admin_casos, nominatim):
    client.force_login(admin_casos)
    client.post(reverse("personas:crear"), {**DATOS_FORM, "latitud": "-33.400000",
                                            "longitud": "-70.600000",
                                            "fuente_geocodificacion": "MANUAL",
                                            "precision_geocodificacion": "ALTA"})
    nominatim.assert_not_called()
    assert Domicilio.objects.get().fuente_geocodificacion == "MANUAL"


def test_direccion_no_encontrada_muestra_error(client, admin_casos):
    client.force_login(admin_casos)
    with mock.patch.object(geocodificacion, "geocodificar", return_value=None):
        respuesta = client.post(reverse("personas:crear"), DATOS_FORM)
    assert respuesta.status_code == 200
    assert "Ubíquela manualmente en el mapa" in respuesta.content.decode()
    assert not PersonaControlada.objects.exists()


@pytest.mark.parametrize("campo,valor,error", [
    ("rut", "12.345.678-9", "El RUT no es válido"),
    ("telefono", "221234567", "+569XXXXXXXX"),
    ("fecha_fin_pena", "2026-01-01", "no puede ser anterior"),
    ("radio_metros", "150", "menor o igual a 100"),
])
def test_validaciones_del_formulario(client, admin_casos, nominatim, campo, valor, error):
    client.force_login(admin_casos)
    respuesta = client.post(reverse("personas:crear"), {**DATOS_FORM, campo: valor})
    assert respuesta.status_code == 200
    assert error in respuesta.content.decode()


def test_rut_duplicado(client, admin_casos, nominatim):
    client.force_login(admin_casos)
    client.post(reverse("personas:crear"), DATOS_FORM)
    respuesta = client.post(reverse("personas:crear"), {**DATOS_FORM, "rut": "12345678-5"})
    assert "Ya existe una persona registrada con este RUT." in respuesta.content.decode()


def test_editar_domicilio_conserva_historial(client, admin_casos, nominatim):
    client.force_login(admin_casos)
    client.post(reverse("personas:crear"), DATOS_FORM)
    persona = PersonaControlada.objects.get()
    anterior = persona.domicilio_vigente
    client.post(reverse("personas:editar", args=[persona.pk]),
                {**DATOS_FORM, "direccion_texto": "Compañía de Jesús 1140",
                 "latitud": "-33.438675", "longitud": "-70.653379",
                 "fuente_geocodificacion": "MANUAL", "precision_geocodificacion": "ALTA"})
    anterior.refresh_from_db()
    assert not anterior.vigente
    assert persona.domicilio_vigente.direccion_texto == "Compañía de Jesús 1140"
    assert persona.domicilios.count() == 2
    assert persona.movimientos.filter(tipo="EDICION").exists()


def test_editar_sin_cambiar_domicilio_no_crea_otro(client, admin_casos, nominatim):
    client.force_login(admin_casos)
    client.post(reverse("personas:crear"), DATOS_FORM)
    persona = PersonaControlada.objects.get()
    d = persona.domicilio_vigente
    client.post(reverse("personas:editar", args=[persona.pk]),
                {**DATOS_FORM, "nombres": "Ana María", "latitud": str(d.latitud),
                 "longitud": str(d.longitud)})
    persona.refresh_from_db()
    assert persona.nombres == "Ana María"
    assert persona.rut == "12345678-5"  # el RUT no se puede cambiar
    assert persona.domicilios.count() == 1


def test_baja_logica(client, admin_casos, nominatim):
    client.force_login(admin_casos)
    client.post(reverse("personas:crear"), DATOS_FORM)
    persona = PersonaControlada.objects.get()
    client.post(reverse("personas:baja", args=[persona.pk]), {"motivo": "Cumplió la pena"})
    persona.refresh_from_db()
    assert persona.estado == "BAJA"
    assert persona.movimientos.get(tipo="BAJA").detalle["motivo"] == "Cumplió la pena"
    # No aparece en la lista por defecto, pero sí al filtrar por bajas
    rut = persona.rut_formateado
    assert rut not in client.get(reverse("personas:lista")).content.decode()
    assert rut in client.get(reverse("personas:lista") + "?estado=BAJA").content.decode()


def test_baja_exige_motivo(client, admin_casos, nominatim):
    client.force_login(admin_casos)
    client.post(reverse("personas:crear"), DATOS_FORM)
    persona = PersonaControlada.objects.get()
    client.post(reverse("personas:baja", args=[persona.pk]), {"motivo": ""})
    persona.refresh_from_db()
    assert persona.estado != "BAJA"


def test_api_geocodificar(client, admin_casos, nominatim):
    client.force_login(admin_casos)
    url = reverse("personas:geocodificar")
    datos = client.get(url, {"direccion": "Av. Libertador 1058", "comuna": "Santiago"}).json()
    assert datos["precision"] == "ALTA"
    assert client.get(url, {"direccion": ""}).status_code == 400


@pytest.mark.parametrize("resultado,esperada", [
    ({"address": {"house_number": "1058", "road": "Av"}}, "ALTA"),
    ({"address": {"road": "Av. República"}, "addresstype": "road"}, "MEDIA"),
    ({"address": {"neighbourhood": "Los Leones"}, "addresstype": "neighbourhood"}, "BAJA"),
])
def test_precision_geocodificacion(resultado, esperada):
    assert geocodificacion.precision_resultado(resultado) == esperada
