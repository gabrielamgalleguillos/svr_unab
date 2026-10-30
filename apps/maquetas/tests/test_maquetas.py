import pytest
from django.urls import reverse

from apps.maquetas.views import PANTALLAS

INTERNAS = ["indice"] + [nombre for _, nombre, *_ in PANTALLAS if nombre != "verificacion"]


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


def test_verificacion_es_publica_y_no_muestra_la_distancia(client):
    respuesta = client.get(reverse("maquetas:verificacion"))
    assert respuesta.status_code == 200
    assert "Proceso completado" in respuesta.content.decode()
    assert "2340" not in respuesta.content.decode()
