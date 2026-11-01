import pytest
from django.urls import reverse

from apps.maquetas.views import PANTALLAS, PUBLICAS

INTERNAS = ["indice"] + [nombre for _, nombre, *_ in PANTALLAS if nombre not in PUBLICAS]


@pytest.mark.django_db
@pytest.mark.parametrize("nombre", INTERNAS)
def test_maqueta_interna_carga_con_sesion(client, carabinero, nombre):
    client.force_login(carabinero)
    respuesta = client.get(reverse(f"maquetas:{nombre}"))
    assert respuesta.status_code == 200


@pytest.mark.django_db
@pytest.mark.parametrize("nombre", INTERNAS)
def test_maqueta_interna_exige_sesion(client, nombre):
    respuesta = client.get(reverse(f"maquetas:{nombre}"))
    assert respuesta.status_code == 302


@pytest.mark.parametrize("nombre", PUBLICAS)
def test_maqueta_publica_carga_sin_sesion(client, nombre):
    assert client.get(reverse(f"maquetas:{nombre}")).status_code == 200


@pytest.mark.django_db
def test_indice_muestra_los_cuatro_sprints(client, carabinero):
    client.force_login(carabinero)
    contenido = client.get(reverse("maquetas:indice")).content.decode()
    for sprint in ("Sprint 0", "Sprint 1", "Sprint 2", "Sprint 3"):
        assert sprint in contenido


def test_enrolamiento_pide_consentimiento_y_no_muestra_el_puntaje(client):
    contenido = client.get(reverse("maquetas:enrolamiento")).content.decode()
    assert "Consentimiento informado" in contenido
    assert "0.712" not in contenido


def test_verificacion_es_publica_y_no_muestra_la_distancia(client):
    respuesta = client.get(reverse("maquetas:verificacion"))
    assert respuesta.status_code == 200
    assert "Proceso completado" in respuesta.content.decode()
    assert "2340" not in respuesta.content.decode()
