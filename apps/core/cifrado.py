"""Almacenamiento cifrado de imágenes biométricas (Fernet: AES-128-CBC + HMAC-SHA256).

Las imágenes nunca se guardan en la base de datos: se escriben cifradas en
BIOMETRIA_ROOT y en la BD queda solo la ruta relativa y el hash SHA-256.
"""
import hashlib
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

from cryptography.fernet import Fernet
from django.conf import settings


@dataclass
class ArchivoCifrado:
    ruta_relativa: str
    sha256: str
    tamano_bytes: int


def _fernet() -> Fernet:
    return Fernet(settings.CLAVE_CIFRADO_BIOMETRIA)


def _raiz() -> Path:
    return Path(settings.BIOMETRIA_ROOT).resolve()


def _ruta_absoluta(ruta_relativa: str) -> Path:
    """Resuelve la ruta e impide salir de BIOMETRIA_ROOT (path traversal)."""
    ruta = (_raiz() / ruta_relativa).resolve()
    if _raiz() not in ruta.parents:
        raise ValueError("Ruta fuera del almacén biométrico.")
    return ruta


def cifrar(datos: bytes) -> bytes:
    return _fernet().encrypt(datos)


def descifrar(datos_cifrados: bytes) -> bytes:
    return _fernet().decrypt(datos_cifrados)


def guardar_cifrado(datos: bytes, subcarpeta: str, extension: str = "jpg") -> ArchivoCifrado:
    nombre = f"{uuid.uuid4().hex}.{extension}.enc"
    ruta_relativa = f"{subcarpeta}/{nombre}"
    ruta = _ruta_absoluta(ruta_relativa)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(cifrar(datos))
    return ArchivoCifrado(ruta_relativa, hashlib.sha256(datos).hexdigest(), len(datos))


def leer_cifrado(ruta_relativa: str, sha256_esperado: str | None = None) -> bytes:
    datos = descifrar(_ruta_absoluta(ruta_relativa).read_bytes())
    if sha256_esperado and hashlib.sha256(datos).hexdigest() != sha256_esperado:
        raise ValueError("La imagen no coincide con su hash: posible alteración.")
    return datos


def eliminar_seguro(ruta_relativa: str) -> bool:
    """Sobrescribe el archivo con bytes aleatorios antes de borrarlo."""
    ruta = _ruta_absoluta(ruta_relativa)
    if not ruta.exists():
        return False
    ruta.write_bytes(os.urandom(ruta.stat().st_size))
    ruta.unlink()
    return True
