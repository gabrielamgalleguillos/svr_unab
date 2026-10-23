import pytest
from django.core.exceptions import ValidationError

from apps.core.run import (calcular_dv, formatear_run, limpiar_run, normalizar_run,
                           validador_run, validar_run)


@pytest.mark.parametrize("cuerpo,dv", [
    ("11111111", "1"),
    ("12345678", "5"),
    ("11111112", "K"),   # resto 10
    ("11111117", "0"),   # resto 11
    ("1000005", "K"),
])
def test_calcular_dv(cuerpo, dv):
    assert calcular_dv(cuerpo) == dv


@pytest.mark.parametrize("run", ["11.111.111-1", "12345678-5", "11111112-k", " 11.111.117-0 ",
                                 "1.000.005-K"])
def test_run_valido(run):
    assert validar_run(run)


@pytest.mark.parametrize("run", ["", "12345678-9", "1234-5", "123456789-0", "abcdefgh-1",
                                 "11.111.111-K", None])
def test_run_invalido(run):
    assert not validar_run(run)


def test_limpiar_y_normalizar():
    assert limpiar_run("11.111.112-k") == "11111112K"
    assert normalizar_run("11.111.112-k") == "11111112-K"
    assert formatear_run("1000005k") == "1.000.005-K"


def test_normalizar_run_invalido_lanza_error():
    with pytest.raises(ValueError):
        normalizar_run("12345678-9")


def test_validador_para_formularios():
    validador_run("12.345.678-5")
    with pytest.raises(ValidationError):
        validador_run("12.345.678-0")
