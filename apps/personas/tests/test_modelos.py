from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.personas.models import Domicilio, PersonaControlada


def test_run_se_guarda_normalizado(datos_persona):
    persona = PersonaControlada.objects.create(**datos_persona)
    assert persona.run == "11111111-1"
    assert persona.run_formateado == "11.111.111-1"
    assert persona.estado == PersonaControlada.Estado.PENDIENTE_ENROLAMIENTO


def test_run_invalido_no_pasa_validacion(datos_persona):
    persona = PersonaControlada(**{**datos_persona, "run": "12.345.678-9"})
    with pytest.raises(ValidationError) as error:
        persona.full_clean()
    assert "run" in error.value.message_dict


def _domicilio(persona, usuario, radio):
    return Domicilio(persona=persona, direccion_texto="Calle Ficticia 123", comuna="Santiago",
                     latitud=Decimal("-33.448900"), longitud=Decimal("-70.669300"),
                     radio_metros=radio, fuente_geocodificacion="NOMINATIM",
                     precision_geocodificacion="ALTA", creado_por=usuario)


@pytest.mark.parametrize("radio", [50, 75, 100])
def test_radio_geocerca_valido(datos_persona, admin_casos, radio):
    persona = PersonaControlada.objects.create(**datos_persona)
    _domicilio(persona, admin_casos, radio).full_clean()


@pytest.mark.parametrize("radio", [49, 101, 500])
def test_radio_geocerca_fuera_de_rango(datos_persona, admin_casos, radio):
    persona = PersonaControlada.objects.create(**datos_persona)
    with pytest.raises(ValidationError):
        _domicilio(persona, admin_casos, radio).full_clean()


def test_domicilio_vigente(datos_persona, admin_casos):
    persona = PersonaControlada.objects.create(**datos_persona)
    antiguo = _domicilio(persona, admin_casos, 100)
    antiguo.vigente = False
    antiguo.save()
    actual = _domicilio(persona, admin_casos, 80)
    actual.save()
    assert persona.domicilio_vigente == actual


def test_radio_por_defecto_es_100(datos_persona, admin_casos):
    persona = PersonaControlada.objects.create(**datos_persona)
    domicilio = Domicilio.objects.create(
        persona=persona, direccion_texto="Calle Ficticia 1", comuna="Santiago",
        latitud=Decimal("-33.4"), longitud=Decimal("-70.6"),
        fuente_geocodificacion="MANUAL", precision_geocodificacion="ALTA", creado_por=admin_casos)
    assert domicilio.radio_metros == 100
