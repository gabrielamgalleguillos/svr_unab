import pytest
from django.core.exceptions import ValidationError

from apps.core.rut import (calcular_dv, formatear_rut, limpiar_rut, normalizar_rut,
                           validador_rut, validar_rut)


@pytest.mark.parametrize("cuerpo,dv", [
    ("11111111", "1"),
    ("12345678", "5"),
    ("11111112", "K"),   # resto 10
    ("11111117", "0"),   # resto 11
    ("1000005", "K"),
])
def test_calcular_dv(cuerpo, dv):
    assert calcular_dv(cuerpo) == dv


@pytest.mark.parametrize("rut", ["11.111.111-1", "12345678-5", "11111112-k", " 11.111.117-0 ",
                                 "1.000.005-K"])
def test_rut_valido(rut):
    assert validar_rut(rut)


@pytest.mark.parametrize("rut", ["", "12345678-9", "1234-5", "123456789-0", "abcdefgh-1",
                                 "11.111.111-K", None])
def test_rut_invalido(rut):
    assert not validar_rut(rut)


def test_limpiar_y_normalizar():
    assert limpiar_rut("11.111.112-k") == "11111112K"
    assert normalizar_rut("11.111.112-k") == "11111112-K"
    assert formatear_rut("1000005k") == "1.000.005-K"


def test_normalizar_rut_invalido_lanza_error():
    with pytest.raises(ValueError):
        normalizar_rut("12345678-9")


def test_validador_para_formularios():
    validador_rut("12.345.678-5")
    with pytest.raises(ValidationError):
        validador_rut("12.345.678-0")
