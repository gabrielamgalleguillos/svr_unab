from datetime import timedelta

import pytest
from django.test import RequestFactory
from django.utils import timezone

from apps.personas.models import PersonaControlada
from apps.verificacion import tokens
from apps.verificacion.models import EventoSeguridad, Token


@pytest.fixture
def persona(datos_persona):
    return PersonaControlada.objects.create(**datos_persona)


@pytest.fixture
def peticion():
    return RequestFactory().get("/", HTTP_USER_AGENT="prueba")


def test_en_la_bd_solo_queda_el_hash(persona):
    token, valor = tokens.emitir(persona, "ENROLAMIENTO", 24)
    assert len(valor) >= 40
    assert token.token_hash == tokens.hash_token(valor)
    assert not Token.objects.filter(token_hash=valor).exists()
    assert token.instancia.ventana_fin - token.instancia.ventana_inicio == timedelta(hours=24)


def test_resolver_valido_inexistente_y_expirado(persona, peticion):
    token, valor = tokens.emitir(persona, "ENROLAMIENTO", 24)
    assert tokens.resolver(peticion, valor) == (tokens.Estado.VALIDO, token)
    assert tokens.resolver(peticion, "no-existe")[0] is tokens.Estado.INEXISTENTE
    assert EventoSeguridad.objects.filter(tipo="TOKEN_INEXISTENTE").exists()
    Token.objects.filter(pk=token.pk).update(expira_en=timezone.now() - timedelta(minutes=1))
    assert tokens.resolver(peticion, valor)[0] is tokens.Estado.EXPIRADO
    token.refresh_from_db()
    assert token.estado == "EXPIRADO"


def test_reutilizar_genera_alerta_de_seguridad(persona, peticion):
    token, valor = tokens.emitir(persona, "ENROLAMIENTO", 24)
    tokens.marcar_usado(token)
    assert tokens.resolver(peticion, valor)[0] is tokens.Estado.USADO
    assert EventoSeguridad.objects.get().tipo == "REUSO_TOKEN"


def test_tres_run_incorrectos_bloquean_15_minutos(persona, peticion):
    token, valor = tokens.emitir(persona, "ENROLAMIENTO", 24)
    assert tokens.verificar_run(peticion, token, "12.345.678-5") == (False, 2)
    assert tokens.verificar_run(peticion, token, "12.345.678-5") == (False, 1)
    assert tokens.verificar_run(peticion, token, "12.345.678-5") == (False, 0)
    token.refresh_from_db()
    assert token.bloqueado_hasta > timezone.now() + timedelta(minutes=14)
    assert tokens.resolver(peticion, valor)[0] is tokens.Estado.BLOQUEADO
    assert EventoSeguridad.objects.filter(tipo="RUN_BLOQUEO").count() == 1


def test_run_correcto_con_o_sin_formato(persona, peticion):
    token, _ = tokens.emitir(persona, "ENROLAMIENTO", 24)
    assert tokens.verificar_run(peticion, token, "11.111.111-1")[0]
    assert tokens.verificar_run(peticion, token, "111111111")[0]


def test_nuevo_enlace_anula_los_anteriores(persona):
    viejo, _ = tokens.emitir(persona, "ENROLAMIENTO", 24)
    assert tokens.anular_activos(persona, "ENROLAMIENTO") == 1
    viejo.refresh_from_db()
    assert viejo.estado == "EXPIRADO"
