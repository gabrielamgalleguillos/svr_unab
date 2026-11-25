import pytest
from django.core.management import call_command
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import reverse

from apps.core import roles
from apps.core.middleware import describir_user_agent
from apps.core.models import RegistroAcceso

UA_ANDROID = ("Mozilla/5.0 (Linux; Android 14; SM-A546E) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36")
UA_IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")
UA_EDGE = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0")


@pytest.mark.parametrize("ua,esperado", [
    (UA_ANDROID, ("Chrome", "Android", "movil")),
    (UA_IPHONE, ("Safari", "iOS", "movil")),
    (UA_EDGE, ("Edge", "Windows", "escritorio")),
])
def test_describir_user_agent(ua, esperado):
    assert describir_user_agent(ua) == esperado


def test_panel_exige_sesion(client, db):
    respuesta = client.get(reverse("core:inicio"))
    assert respuesta.status_code == 302
    assert reverse("core:login") in respuesta.url


def test_login_con_correo(client, admin_casos):
    respuesta = client.post(reverse("core:login"),
                            {"username": "admin.casos@svr.test", "password": "Clave-Segura-2026"})
    assert respuesta.status_code == 302
    respuesta = client.get(reverse("core:inicio"))
    assert respuesta.status_code == 200
    assert "Administrador de casos" in respuesta.content.decode()


def test_login_incorrecto_muestra_error(client, admin_casos):
    respuesta = client.post(reverse("core:login"),
                            {"username": "admin.casos@svr.test", "password": "otra"})
    assert respuesta.status_code == 200
    assert "Correo o contraseña incorrectos." in respuesta.content.decode()


def test_salud(client, db):
    respuesta = client.get(reverse("core:salud"))
    assert respuesta.status_code == 200
    assert respuesta.json()["estado"] == "ok"


def test_se_registra_cada_acceso_con_dispositivo(client, carabinero):
    client.force_login(carabinero)
    client.get(reverse("core:inicio"), HTTP_USER_AGENT=UA_ANDROID)
    registro = RegistroAcceso.objects.get(ruta="/")
    assert registro.usuario == carabinero
    assert (registro.navegador, registro.sistema_operativo, registro.tipo_dispositivo) == \
        ("Chrome", "Android", "movil")
    assert registro.codigo_respuesta == 200


def test_no_se_registran_estaticos_ni_salud(client, db):
    client.get("/static/css/svr.css")
    client.get(reverse("core:salud"))
    assert not RegistroAcceso.objects.exists()


def test_rol_requerido(admin_casos, carabinero):
    @roles.rol_requerido(roles.CARABINEROS)
    def vista_carabineros(request):
        return HttpResponse("ok")

    request = RequestFactory().get("/")
    request.user = carabinero
    assert vista_carabineros(request).status_code == 200

    from django.core.exceptions import PermissionDenied
    request.user = admin_casos
    with pytest.raises(PermissionDenied):
        vista_carabineros(request)


def test_crear_roles_es_idempotente(grupos):
    call_command("crear_roles", verbosity=0)
    ac = grupos[roles.ADMIN_CASOS]
    fc = grupos[roles.CARABINEROS]
    assert ac.permissions.count() == len(roles.PERMISOS[roles.ADMIN_CASOS])
    # Ambos ven imágenes biométricas: el administrador en el enrolamiento y Carabineros en la
    # revisión manual de verificaciones (S3-06). Cada visualización queda auditada.
    assert ac.permissions.filter(codename="ver_imagen_biometrica").exists()
    assert fc.permissions.filter(codename="ver_imagen_biometrica").exists()
    # Solo Carabineros edita visitas (las propias, S3-04)
    assert fc.permissions.filter(codename="change_visitapresencial").exists()
    # Solo Carabineros registra visitas presenciales
    assert fc.permissions.filter(codename="add_visitapresencial").exists()
    assert not ac.permissions.filter(codename="add_visitapresencial").exists()
