"""Validación y formato del RUT chileno (dígito verificador por módulo 11)."""
import re

from django.core.exceptions import ValidationError

_PATRON = re.compile(r"^(\d{7,8})([0-9K])$")


def limpiar_rut(rut: str) -> str:
    """Quita puntos, guion y espacios, y deja la K en mayúscula."""
    return re.sub(r"[.\-\s]", "", str(rut or "")).upper()


def calcular_dv(cuerpo: str) -> str:
    suma, factor = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * factor
        factor = 2 if factor == 7 else factor + 1
    resto = 11 - suma % 11
    if resto == 11:
        return "0"
    if resto == 10:
        return "K"
    return str(resto)


def validar_rut(rut: str) -> bool:
    coincidencia = _PATRON.match(limpiar_rut(rut))
    if not coincidencia:
        return False
    cuerpo, dv = coincidencia.groups()
    return calcular_dv(cuerpo) == dv


def normalizar_rut(rut: str) -> str:
    """Devuelve el RUT en el formato que se guarda en la BD: 12345678-K."""
    if not validar_rut(rut):
        raise ValueError(f"RUT inválido: {rut}")
    limpio = limpiar_rut(rut)
    return f"{limpio[:-1]}-{limpio[-1]}"


def formatear_rut(rut: str) -> str:
    """Formato de presentación: 12.345.678-K."""
    cuerpo, dv = normalizar_rut(rut).split("-")
    return f"{int(cuerpo):,}".replace(",", ".") + f"-{dv}"


def validador_rut(valor: str) -> None:
    """Validador para campos de modelos y formularios."""
    if not validar_rut(valor):
        raise ValidationError("El RUT no es válido (revise el dígito verificador).")
