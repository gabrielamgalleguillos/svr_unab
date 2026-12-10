"""Página de ayuda: manual de usuario por rol."""
import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db

URL = reverse("core:ayuda")
RESPONSABLE = 'id="responsable"'
ADMIN = 'id="admin-casos"'
CARABINEROS = 'id="carabineros"'
PERSONA = 'id="persona"'


def pagina(client, usuario):
    client.force_login(usuario)
    respuesta = client.get(URL)
    assert respuesta.status_code == 200
    return respuesta.content.decode()


def test_exige_sesion(client):
    respuesta = client.get(URL)
    assert respuesta.status_code == 302 and "/ingresar/" in respuesta["Location"]


def test_administrador_de_casos_ve_solo_su_manual(client, admin_casos):
    html = pagina(client, admin_casos)
    assert ADMIN in html and PERSONA in html
    assert CARABINEROS not in html and RESPONSABLE not in html


def test_carabinero_ve_solo_su_manual(client, carabinero):
    html = pagina(client, carabinero)
    assert CARABINEROS in html and PERSONA in html
    assert ADMIN not in html and RESPONSABLE not in html


def test_responsable_ve_todos_los_manuales(client, django_user_model):
    jefa = django_user_model.objects.create_superuser(username="jefa", email="jefa@svr.test",
                                                      password=None)
    html = pagina(client, jefa)
    assert all(s in html for s in (RESPONSABLE, ADMIN, CARABINEROS, PERSONA))


def test_usuario_sin_rol_recibe_aviso(client, django_user_model):
    sin_rol = django_user_model.objects.create_user(username="nadie", email="nadie@svr.test",
                                                    password=None)
    html = pagina(client, sin_rol)
    assert "no tiene un rol asignado" in html
    assert ADMIN not in html and CARABINEROS not in html


def test_icono_de_ayuda_junto_a_cerrar_sesion(client, admin_casos):
    client.force_login(admin_casos)
    html = client.get(reverse("core:inicio")).content.decode()
    ayuda = html.index(f'href="{URL}"')
    assert ayuda < html.index("Cerrar sesión") and "fa-circle-question" in html


def test_manual_usa_los_valores_de_la_configuracion(client, carabinero, settings):
    settings.NOTIFICACION_REINTENTO_MINUTOS = 7
    assert "reintenta a los 7 minutos" in pagina(client, carabinero)
