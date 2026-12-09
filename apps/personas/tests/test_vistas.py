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
    "run": "12.345.678-5", "nombres": "Ana", "apellidos": "Ficticia Prueba",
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
    assert persona.run == "12345678-5"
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
    ("run", "12.345.678-9", "El RUN no es válido"),
    ("telefono", "221234567", "8 dígitos del celular"),
    ("region", "", "obligatorio"),
    ("fecha_fin_pena", "2026-01-01", "no puede ser anterior"),
    ("radio_metros", "150", "menor o igual a 100"),
])
def test_validaciones_del_formulario(client, admin_casos, nominatim, campo, valor, error):
    client.force_login(admin_casos)
    respuesta = client.post(reverse("personas:crear"), {**DATOS_FORM, campo: valor})
    assert respuesta.status_code == 200
    assert error in respuesta.content.decode()


def test_run_duplicado(client, admin_casos, nominatim):
    client.force_login(admin_casos)
    client.post(reverse("personas:crear"), DATOS_FORM)
    respuesta = client.post(reverse("personas:crear"), {**DATOS_FORM, "run": "12345678-5"})
    assert "Ya existe una persona registrada con este RUN." in respuesta.content.decode()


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
    assert persona.domicilio_vigente.direccion_texto == "COMPAÑÍA DE JESÚS 1140"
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
    assert persona.nombres == "ANA MARÍA"
    assert persona.run == "12345678-5"  # el RUN no se puede cambiar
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
    run = persona.run_formateado
    assert run not in client.get(reverse("personas:lista")).content.decode()
    assert run in client.get(reverse("personas:lista") + "?estado=BAJA").content.decode()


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


def test_registros_en_mayusculas_y_correo_en_minusculas(client, admin_casos, nominatim):
    client.force_login(admin_casos)
    client.post(reverse("personas:crear"), {**DATOS_FORM, "nombres": "ana maría",
                                            "email": "Ana.Ficticia@Correo.CL"})
    persona = PersonaControlada.objects.get()
    assert (persona.nombres, persona.apellidos) == ("ANA MARÍA", "FICTICIA PRUEBA")
    assert persona.email == "ana.ficticia@correo.cl"
    d = persona.domicilio_vigente
    assert (d.direccion_texto, d.comuna, d.region) == (
        "AV. LIBERTADOR BERNARDO O'HIGGINS 1058", "SANTIAGO", "METROPOLITANA")


def test_correo_opcional_y_resto_obligatorio(client, admin_casos, nominatim):
    from apps.personas.forms import PersonaForm
    form = PersonaForm()
    obligatorios = {n for n, c in form.fields.items() if c.required}
    assert "email" not in obligatorios
    assert obligatorios == set(form.fields) - {"email"}


@pytest.mark.parametrize("escrito", ["12345678", "912345678", "+56912345678", "56912345678",
                                     "1234 5678"])
def test_telefono_con_prefijo_fijo(escrito):
    from apps.personas.forms import normalizar_celular
    assert normalizar_celular(escrito) == "+56912345678"


@pytest.mark.parametrize("escrito", ["1234567", "221234567", "+56221234567", ""])
def test_telefono_invalido(escrito):
    from apps.personas.forms import normalizar_celular
    assert normalizar_celular(escrito) is None


def test_editar_muestra_solo_los_8_digitos(client, admin_casos, nominatim):
    client.force_login(admin_casos)
    client.post(reverse("personas:crear"), DATOS_FORM)
    persona = PersonaControlada.objects.get()
    html = client.get(reverse("personas:editar", args=[persona.pk])).content.decode()
    assert 'value="12345678"' in html and "+569" in html


FEATURE_PHOTON = {
    "geometry": {"coordinates": [-70.6211027, -33.4290115]},
    "properties": {"street": "Avenida Providencia", "housenumber": "1234", "name": "Normandie",
                   "city": "Providencia", "state": "Región Metropolitana de Santiago",
                   "countrycode": "CL"},
}


def test_sugerencia_completa_comuna_y_region():
    s = geocodificacion._sugerencia(FEATURE_PHOTON)
    assert s == {"direccion": "AVENIDA PROVIDENCIA 1234", "comuna": "PROVIDENCIA",
                 "region": "REGIÓN METROPOLITANA DE SANTIAGO", "lat": -33.429012,
                 "lon": -70.621103, "precision": "ALTA",
                 "etiqueta": "AVENIDA PROVIDENCIA 1234, PROVIDENCIA, REGIÓN METROPOLITANA DE SANTIAGO"}
    otro_pais = {**FEATURE_PHOTON, "properties": {**FEATURE_PHOTON["properties"], "countrycode": "AR"}}
    assert geocodificacion._sugerencia(otro_pais) is None


def test_api_sugerencias(client, admin_casos, carabinero):
    respuesta = mock.Mock(status_code=200)
    respuesta.json.return_value = {"features": [FEATURE_PHOTON, FEATURE_PHOTON]}
    client.force_login(admin_casos)
    with mock.patch.object(geocodificacion.requests, "get", return_value=respuesta) as get:
        datos = client.get(reverse("personas:sugerencias"), {"q": "providencia 1234"}).json()
        client.get(reverse("personas:sugerencias"), {"q": "providencia 1234"})  # desde caché
    assert len(datos["sugerencias"]) == 1  # duplicados eliminados
    assert get.call_count == 1
    assert client.get(reverse("personas:sugerencias"), {"q": "ab"}).json() == {"sugerencias": []}
    client.force_login(carabinero)
    assert client.get(reverse("personas:sugerencias"), {"q": "providencia"}).status_code == 403


def test_editar_con_la_direccion_en_minusculas_no_crea_otro_domicilio(client, admin_casos,
                                                                      nominatim):
    client.force_login(admin_casos)
    client.post(reverse("personas:crear"), DATOS_FORM)
    persona = PersonaControlada.objects.get()
    d = persona.domicilio_vigente
    client.post(reverse("personas:editar", args=[persona.pk]),
                {**DATOS_FORM, "direccion_texto": d.direccion_texto.lower(),
                 "comuna": "santiago", "region": "metropolitana",
                 "latitud": str(d.latitud), "longitud": str(d.longitud)})
    assert persona.domicilios.count() == 1


def test_sugerencias_avisan_si_photon_no_responde(client, admin_casos):
    """Si Photon no responde se avisa al formulario y no se reintenta en cada tecla."""
    from django.core.cache import cache
    cache.delete(geocodificacion.CLAVE_PHOTON_CAIDO)
    client.force_login(admin_casos)
    with mock.patch.object(geocodificacion.requests, "get",
                           side_effect=geocodificacion.requests.Timeout) as get:
        datos = client.get(reverse("personas:sugerencias"), {"q": "copao 304, puente alto"}).json()
        otra = client.get(reverse("personas:sugerencias"), {"q": "copao 304"}).json()
    assert datos == {"sugerencias": [], "disponible": False}
    assert otra == {"sugerencias": [], "disponible": False}
    assert get.call_count == 1
    cache.delete(geocodificacion.CLAVE_PHOTON_CAIDO)
