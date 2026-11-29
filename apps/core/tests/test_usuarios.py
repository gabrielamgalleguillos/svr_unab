"""Administración de usuarios desde el sitio (solo superusuario)."""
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
def test_solo_el_superusuario_entra(client, admin_casos, ruta):
    client.force_login(admin_casos)
    assert client.get(reverse(ruta)).status_code == 403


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
