"""QA-03: revisión de seguridad. Complementa las pruebas de permisos de cada módulo con un
barrido de todas las rutas y con el límite de intentos de ingreso."""
import pytest
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from apps.core import forms as formularios

# Rutas públicas por diseño: el ingreso, el monitor de disponibilidad y los enlaces de un solo
# uso de la persona controlada (protegidos por el token, no por una sesión). Las maquetas de las
# pantallas de la persona también son públicas: solo muestran datos ficticios fijos, igual que el
# instructivo en PDF de la persona controlada (no tiene cuenta para entrar a Ayuda).
PUBLICAS = {"core:login", "core:salud", "core:instructivo_pdf", "maquetas:ingreso",
            "maquetas:enrolamiento", "maquetas:verificacion"}
PUBLICAS_CON_TOKEN = {"biometria", "verificacion"}
PASOS_CON_TOKEN = {"enrolamiento", "consentimiento", "run", "fotos", "estado", "verificar",
                   "ubicacion", "selfie"}


def rutas(resolver=None, espacio=""):
    """Todas las rutas con nombre del sitio, como «espacio:nombre» y sus argumentos."""
    for patron in (resolver or get_resolver()).url_patterns:
        if isinstance(patron, URLResolver):
            hijo = f"{espacio}{patron.namespace}:" if patron.namespace else espacio
            yield from rutas(patron, hijo)
        elif isinstance(patron, URLPattern) and patron.name:
            yield f"{espacio}{patron.name}", list(patron.pattern.converters)


def _internas():
    for nombre, params in rutas():
        espacio, _, paso = nombre.partition(":")
        if nombre in PUBLICAS or nombre.startswith("admin:"):
            continue
        if espacio in PUBLICAS_CON_TOKEN and paso in PASOS_CON_TOKEN:
            continue
        yield nombre, params


@pytest.mark.django_db
@pytest.mark.parametrize("nombre,params", list(_internas()), ids=lambda v: v
                         if isinstance(v, str) else "")
def test_ninguna_pantalla_interna_responde_sin_sesion(nombre, params):
    url = reverse(nombre, args=[("x" * 43 if p == "valor" else 1) for p in params])
    for metodo in ("get", "post"):
        r = getattr(Client(), metodo)(url)
        assert r.status_code in (302, 403, 404, 405), (metodo, url, r.status_code)
        if r.status_code == 302:
            assert reverse("core:login") in r.url, (metodo, url, r.url)


@pytest.mark.django_db
@pytest.mark.parametrize("paso", ["", "run/", "ubicacion/", "selfie/", "estado/"])
def test_enlaces_publicos_con_token_falso_no_revelan_nada(paso):
    r = Client().get(f"/verificar/{'x' * 43}/{paso}")
    assert r.status_code in (403, 404, 405, 410)
    assert "Persona" not in r.content.decode()


def test_admin_de_django_usa_el_ingreso_del_sistema(client, db):
    r = client.get("/admin/login/?next=/admin/")
    assert r.status_code == 302 and r.url.startswith(reverse("core:login"))
    assert "next=/admin/" in r.url


def test_ingreso_se_bloquea_tras_5_fallos_por_correo(client, admin_casos):
    url = reverse("core:login")
    for _ in range(formularios.LOGIN_MAX_POR_CORREO):
        r = client.post(url, {"username": "admin.casos@svr.test", "password": "incorrecta"})
        assert "Correo o contraseña incorrectos" in r.content.decode()
    # Ni siquiera la contraseña correcta entra mientras dura el bloqueo
    r = client.post(url, {"username": "ADMIN.casos@svr.test", "password": "Clave-Segura-2026"})
    assert r.status_code == 200 and "Demasiados intentos" in r.content.decode()
    assert "_auth_user_id" not in client.session


def test_ingreso_correcto_reinicia_el_contador(client, admin_casos):
    url = reverse("core:login")
    for _ in range(formularios.LOGIN_MAX_POR_CORREO - 1):
        client.post(url, {"username": "admin.casos@svr.test", "password": "incorrecta"})
    assert client.post(url, {"username": "admin.casos@svr.test",
                             "password": "Clave-Segura-2026"}).status_code == 302
    client.logout()
    client.post(url, {"username": "admin.casos@svr.test", "password": "incorrecta"})
    assert client.post(url, {"username": "admin.casos@svr.test",
                             "password": "Clave-Segura-2026"}).status_code == 302


def test_ingreso_se_bloquea_por_ip_aunque_cambie_el_correo(client, db, settings):
    url = reverse("core:login")
    for n in range(formularios.LOGIN_MAX_POR_IP):
        client.post(url, {"username": f"cuenta{n}@svr.test", "password": "x"})
    r = client.post(url, {"username": "otra@svr.test", "password": "x"})
    assert "Demasiados intentos" in r.content.decode()


@pytest.mark.django_db
def test_cabeceras_de_seguridad():
    r = Client().get(reverse("core:login"))
    assert r["X-Frame-Options"] == "DENY"
    assert r["X-Content-Type-Options"] == "nosniff"
    assert r["Referrer-Policy"] == "same-origin"
    assert "csrftoken" in r.cookies  # el formulario lleva token CSRF
