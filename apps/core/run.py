"""Validación y formato del RUN chileno (dígito verificador por módulo 11)."""
import re

from django.core.exceptions import ValidationError

_PATRON = re.compile(r"^(\d{7,8})([0-9K])$")


def limpiar_run(run: str) -> str:
    """Quita puntos, guion y espacios, y deja la K en mayúscula."""
    return re.sub(r"[.\-\s]", "", str(run or "")).upper()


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


def validar_run(run: str) -> bool:
    coincidencia = _PATRON.match(limpiar_run(run))
    if not coincidencia:
        return False
    cuerpo, dv = coincidencia.groups()
    return calcular_dv(cuerpo) == dv


def normalizar_run(run: str) -> str:
    """Devuelve el RUN en el formato que se guarda en la BD: 12345678-K."""
    if not validar_run(run):
        raise ValueError(f"RUN inválido: {run}")
    limpio = limpiar_run(run)
    return f"{limpio[:-1]}-{limpio[-1]}"


def formatear_run(run: str) -> str:
    """Formato de presentación: 12.345.678-K."""
    cuerpo, dv = normalizar_run(run).split("-")
    return f"{int(cuerpo):,}".replace(",", ".") + f"-{dv}"


def validador_run(valor: str) -> None:
    """Validador para campos de modelos y formularios."""
    if not validar_run(valor):
        raise ValidationError("El RUN no es válido (revise el dígito verificador).")
