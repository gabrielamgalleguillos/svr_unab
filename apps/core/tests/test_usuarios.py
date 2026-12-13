"""Administración de usuarios desde el sitio (superusuario y administrador de casos)."""
import pytest
from django.urls import reverse

from apps.core import roles
from apps.core.models import Auditoria, Usuario

CLAVE = "Clave-Nueva-Segura-2026"


@pytest.fixture
def superusuario(grupos):
    return Usuario.objects.create_superuser(
        username="super@svr.test", email="super@svr.test", password=CLAVE,
        nombre_completo="Administración SVR")


@pytest.fixture
def cliente_super(client, superusuario):
    client.force_login(superusuario)
    return client


def datos_nuevo(**extra):
    return {"nombre_completo": "Ana Ficticia", "email": "Ana.Ficticia@svr.test",
            "codigo_funcionario": "123", "rol": roles.CARABINEROS,
            "clave": CLAVE, "clave2": CLAVE, **extra}


@pytest.mark.parametrize("ruta", ["core:usuarios", "core:usuario_nuevo"])
def test_entran_el_superusuario_y_el_administrador_de_casos(client, admin_casos, carabinero,
                                                             superusuario, ruta):
    for usuario, codigo in ((carabinero, 403), (admin_casos, 200), (superusuario, 200)):
        client.force_login(usuario)
        assert client.get(reverse(ruta)).status_code == codigo


def test_el_administrador_de_casos_crea_usuarios_pero_no_superusuarios(client, admin_casos,
                                                                        superusuario):
    client.force_login(admin_casos)
    resp = client.post(reverse("core:usuario_nuevo"),
                       datos_nuevo(is_superuser="on", is_staff="on"))
    assert resp.status_code == 302
    nuevo = Usuario.objects.get(email="ana.ficticia@svr.test")
    assert not nuevo.is_superuser and not nuevo.is_staff
    assert roles.tiene_rol(nuevo, roles.CARABINEROS)
    assert Auditoria.objects.filter(accion="crear_usuario", usuario=admin_casos).exists()
    # Tampoco puede cambiarle la contraseña ni los datos a la responsable del sistema
    hash_antes = superusuario.password
    for ruta in ("core:usuario_editar", "core:usuario_clave"):
        assert client.get(reverse(ruta, args=[superusuario.pk])).status_code == 404
        assert client.post(reverse(ruta, args=[superusuario.pk]),
                           {"clave": CLAVE, "clave2": CLAVE}).status_code == 404
    superusuario.refresh_from_db()
    assert superusuario.password == hash_antes


def test_crea_funcionario_con_rol_y_auditoria(cliente_super):
    resp = cliente_super.post(reverse("core:usuario_nuevo"), datos_nuevo())
    assert resp.status_code == 302
    u = Usuario.objects.get(email="ana.ficticia@svr.test")
    assert u.check_password(CLAVE) and u.username == u.email
    assert roles.nombre_rol(u) == roles.CARABINEROS
    assert Auditoria.objects.filter(accion="crear_usuario", entidad_id=str(u.pk)).exists()


def test_rechaza_contrasena_debil_o_distinta(cliente_super):
    resp = cliente_super.post(reverse("core:usuario_nuevo"), datos_nuevo(clave="1234", clave2="1234"))
    assert resp.status_code == 200 and not Usuario.objects.filter(email="ana.ficticia@svr.test").exists()
    resp = cliente_super.post(reverse("core:usuario_nuevo"), datos_nuevo(clave2="Otra-Clave-2026"))
    assert "no coinciden" in resp.content.decode()


def test_editar_cambia_el_rol_y_desactiva(cliente_super, carabinero):
    resp = cliente_super.post(reverse("core:usuario_editar", args=[carabinero.pk]), {
        "nombre_completo": carabinero.nombre_completo, "email": carabinero.email,
        "codigo_funcionario": "", "rol": roles.ADMIN_CASOS})  # sin is_active: queda desactivada
    assert resp.status_code == 302
    carabinero.refresh_from_db()
    assert roles.nombre_rol(carabinero) == roles.ADMIN_CASOS and not carabinero.is_active


def test_cambiar_contrasena(cliente_super, carabinero):
    resp = cliente_super.post(reverse("core:usuario_clave", args=[carabinero.pk]),
                              {"clave": CLAVE, "clave2": CLAVE})
    assert resp.status_code == 302
    carabinero.refresh_from_db()
    assert carabinero.check_password(CLAVE)


def test_no_se_edita_otro_superusuario(cliente_super, superusuario):
    assert cliente_super.get(reverse("core:usuario_editar", args=[superusuario.pk])).status_code == 404


def test_el_administrador_de_casos_no_ve_al_supervisor(client, admin_casos, superusuario):
    client.force_login(admin_casos)
    html = client.get(reverse("core:usuarios")).content.decode()
    assert superusuario.email not in html and admin_casos.email in html
    html = client.get(reverse("core:usuarios"), {"q": "super"}).content.decode()
    assert superusuario.email not in html
    client.force_login(superusuario)
    assert superusuario.email in client.get(reverse("core:usuarios")).content.decode()
