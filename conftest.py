import datetime

import pytest
from django.contrib.auth.models import Group
from django.core.management import call_command

from apps.core import roles
from apps.core.models import Usuario


@pytest.fixture(autouse=True)
def cache_limpia():
    """El límite de intentos de ingreso usa la caché: cada prueba parte sin contadores."""
    from django.core.cache import cache
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def grupos(db):
    call_command("crear_roles", verbosity=0)
    return {g.name: g for g in Group.objects.all()}


def _crear_usuario(email, rol, grupos):
    usuario = Usuario.objects.create_user(
        username=email.split("@")[0], email=email, password="Clave-Segura-2026",
        nombre_completo=f"Funcionario {email.split('@')[0]}",
        institucion=Usuario.Institucion.CARABINEROS,
    )
    usuario.groups.add(grupos[rol])
    return usuario


@pytest.fixture
def admin_casos(grupos):
    return _crear_usuario("admin.casos@svr.test", roles.ADMIN_CASOS, grupos)


@pytest.fixture
def carabinero(grupos):
    return _crear_usuario("carabinero@svr.test", roles.CARABINEROS, grupos)


@pytest.fixture
def datos_persona(admin_casos):
    """Datos ficticios para crear una persona controlada."""
    return dict(
        run="11.111.111-1", nombres="Persona", apellidos="De Prueba",
        telefono="+56900000000", tipo_pena="RECLUSION_NOCTURNA",
        hora_inicio_control=datetime.time(22, 0), hora_fin_control=datetime.time(6, 0),
        fecha_inicio_pena=datetime.date(2026, 11, 1), fecha_fin_pena=datetime.date(2027, 11, 1),
        creado_por=admin_casos,
    )
