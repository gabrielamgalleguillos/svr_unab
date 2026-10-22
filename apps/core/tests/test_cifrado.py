import hashlib

import pytest
from cryptography.fernet import InvalidToken

from apps.core import cifrado

IMAGEN = b"\xff\xd8\xff\xe0 bytes de una imagen jpeg de prueba \xff\xd9"


@pytest.fixture(autouse=True)
def almacen_temporal(settings, tmp_path):
    settings.BIOMETRIA_ROOT = tmp_path


def test_guardar_y_leer_ida_y_vuelta(tmp_path):
    archivo = cifrado.guardar_cifrado(IMAGEN, "enrolamiento")
    assert archivo.sha256 == hashlib.sha256(IMAGEN).hexdigest()
    assert archivo.tamano_bytes == len(IMAGEN)
    assert cifrado.leer_cifrado(archivo.ruta_relativa, archivo.sha256) == IMAGEN


def test_el_archivo_en_disco_no_es_legible(tmp_path):
    archivo = cifrado.guardar_cifrado(IMAGEN, "enrolamiento")
    contenido = (tmp_path / archivo.ruta_relativa).read_bytes()
    assert IMAGEN not in contenido
    assert not contenido.startswith(b"\xff\xd8")  # ya no es un JPEG


def test_hash_distinto_detecta_alteracion():
    archivo = cifrado.guardar_cifrado(IMAGEN, "enrolamiento")
    with pytest.raises(ValueError):
        cifrado.leer_cifrado(archivo.ruta_relativa, "0" * 64)


def test_otra_clave_no_puede_descifrar(settings):
    archivo = cifrado.guardar_cifrado(IMAGEN, "enrolamiento")
    from cryptography.fernet import Fernet
    settings.CLAVE_CIFRADO_BIOMETRIA = Fernet.generate_key()
    with pytest.raises(InvalidToken):
        cifrado.leer_cifrado(archivo.ruta_relativa)


def test_no_permite_salir_del_almacen():
    with pytest.raises(ValueError):
        cifrado.leer_cifrado("../../.env")


def test_eliminar_seguro(tmp_path):
    archivo = cifrado.guardar_cifrado(IMAGEN, "verificacion")
    assert cifrado.eliminar_seguro(archivo.ruta_relativa)
    assert not (tmp_path / archivo.ruta_relativa).exists()
    assert not cifrado.eliminar_seguro(archivo.ruta_relativa)
