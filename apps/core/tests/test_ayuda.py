"""Ayuda: cada usuario ve y descarga solo el manual en PDF de su propio rol."""
import pytest
from django.urls import reverse

from apps.core import manuales

pytestmark = pytest.mark.django_db

URL = reverse("core:ayuda")
PDF = reverse("core:manual_pdf")
VER = reverse("core:manual_ver")


@pytest.fixture
def carpeta(tmp_path, monkeypatch):
    """PDF falsos en una carpeta temporal: las pruebas no dependen del navegador."""
    monkeypatch.setattr(manuales, "CARPETA", tmp_path)
    for clave, (archivo, _, _) in manuales.MANUALES.items():
        (tmp_path / archivo).write_bytes(b"%PDF-1.4 " + clave.encode())
    return tmp_path


@pytest.fixture
def jefa(django_user_model):
    return django_user_model.objects.create_superuser(username="jefa", email="jefa@svr.test",
                                                      password=None)


@pytest.fixture
def sin_rol(django_user_model):
    return django_user_model.objects.create_user(username="nadie", email="nadie@svr.test",
                                                 password=None)


def pdf_de(client, usuario, **extra):
    client.force_login(usuario)
    return client.get(PDF, extra)


def test_exige_sesion(client, carpeta):
    for url in (URL, PDF, VER):
        respuesta = client.get(url)
        assert respuesta.status_code == 302 and "/ingresar/" in respuesta["Location"]


@pytest.mark.parametrize("usuario, clave", [("admin_casos", "admin_casos"),
                                            ("carabinero", "carabineros"),
                                            ("jefa", "responsable")])
def test_cada_rol_recibe_solo_su_manual(client, carpeta, request, usuario, clave):
    respuesta = pdf_de(client, request.getfixturevalue(usuario))
    assert respuesta.status_code == 200 and respuesta["Content-Type"] == "application/pdf"
    assert b"".join(respuesta.streaming_content) == b"%PDF-1.4 " + clave.encode()
    assert "inline" in respuesta["Content-Disposition"]
    # Se puede mostrar dentro de la pantalla de Ayuda (mismo sitio), no en otros sitios
    assert respuesta["X-Frame-Options"] == "SAMEORIGIN"


def test_pantalla_de_ayuda_muestra_el_manual_del_rol(client, carpeta, carabinero):
    client.force_login(carabinero)
    html = client.get(URL).content.decode()
    assert "Funcionario de Carabineros" in html and f'src="{VER}"' in html
    assert f"{PDF}?descargar=1" in html


@pytest.mark.parametrize("usuario, propio, ajeno", [
    ("admin_casos", "Nuevo usuario", "Guardar visita"),
    ("carabinero", "Guardar visita", "Nuevo usuario")])
def test_manual_en_pagina_solo_del_rol(client, request, usuario, propio, ajeno):
    client.force_login(request.getfixturevalue(usuario))
    respuesta = client.get(VER)
    html = respuesta.content.decode()
    assert respuesta.status_code == 200 and respuesta["X-Frame-Options"] == "SAMEORIGIN"
    assert propio in html and ajeno not in html


def test_descargar(client, carpeta, admin_casos):
    respuesta = pdf_de(client, admin_casos, descargar="1")
    assert "attachment" in respuesta["Content-Disposition"]
    assert "manual_administrador_de_casos.pdf" in respuesta["Content-Disposition"]


def test_usuario_sin_rol_no_recibe_manual(client, carpeta, sin_rol):
    assert pdf_de(client, sin_rol).status_code == 403
    assert client.get(VER).status_code == 403
    html = client.get(URL).content.decode()
    assert "no tiene un rol asignado" in html and PDF not in html and VER not in html


def test_manual_no_generado(client, tmp_path, monkeypatch, carabinero):
    monkeypatch.setattr(manuales, "CARPETA", tmp_path)
    assert pdf_de(client, carabinero).status_code == 404
    html = client.get(URL).content.decode()
    assert "aún no está generada" in html and f'src="{VER}"' in html and "descargar=1" not in html


def test_icono_de_ayuda_junto_a_cerrar_sesion(client, admin_casos):
    client.force_login(admin_casos)
    html = client.get(reverse("core:inicio")).content.decode()
    ayuda = html.index(f'href="{URL}"')
    assert ayuda < html.index("Cerrar sesión") and "fa-circle-question" in html


def test_contenido_por_rol_y_valores_de_configuracion(settings):
    settings.NOTIFICACION_REINTENTO_MINUTOS = 7
    admin = manuales.html("admin_casos")
    carab = manuales.html("carabineros")
    responsable = manuales.html("responsable")
    assert "reintenta solo a los 7 minutos" in admin
    assert "Nuevo usuario" in admin and "Métricas" not in admin
    assert "Guardar visita" in carab and "Nuevo usuario" not in carab
    assert all(t in responsable for t in ("Disponibilidad", "Nuevo usuario", "Guardar visita"))


INSTRUCTIVO = reverse("core:instructivo_pdf")


def test_instructivo_es_publico(client, carpeta):
    (carpeta / manuales.ARCHIVO_INSTRUCTIVO).write_bytes(b"%PDF-1.4 persona")
    respuesta = client.get(INSTRUCTIVO)  # la persona controlada no tiene cuenta
    assert respuesta.status_code == 200 and respuesta["Content-Type"] == "application/pdf"
    assert b"".join(respuesta.streaming_content) == b"%PDF-1.4 persona"


def test_instructivo_no_generado(client, tmp_path, monkeypatch):
    monkeypatch.setattr(manuales, "CARPETA", tmp_path)
    assert client.get(INSTRUCTIVO).status_code == 404


def test_instructivo_enlazado_en_ayuda(client, carpeta, carabinero):
    client.force_login(carabinero)
    assert INSTRUCTIVO in client.get(URL).content.decode()


def test_contenido_del_instructivo(settings):
    settings.RUN_MAX_INTENTOS = 4
    html = manuales.html(manuales.INSTRUCTIVO)
    assert "Instructivo para la persona controlada" in html and "Tiene 4 intentos" in html
    # Nada interno del sistema: ni resultados, ni prioridades, ni revisión manual
    assert all(t not in html for t in ("Prioridad", "Revisión", "geocerca", "Falla biométrica"))
