"""QA-06: supresión segura de imágenes y ubicaciones exactas (comando suprimir_biometria)."""
import io

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.biometria.models import Enrolamiento, ImagenCifrada
from apps.core import cifrado
from apps.core.models import Auditoria
from apps.personas.models import PersonaControlada
from apps.verificacion import servicios, tokens
from apps.verificacion.models import InstanciaControl, IntentoVerificacion


@pytest.fixture(autouse=True)
def almacen(settings, tmp_path):
    settings.BIOMETRIA_ROOT = tmp_path


def persona_con_datos(datos_persona, run):
    persona = PersonaControlada.objects.create(**{**datos_persona, "run": run,
                                                  "estado": "ACTIVA"})
    enrolamiento = Enrolamiento.objects.create(persona=persona, vigente=True, estado="APROBADO")
    archivo = cifrado.guardar_cifrado(b"imagen ficticia", f"enrolamiento/{persona.pk}")
    imagen = ImagenCifrada.objects.create(tipo="SELFIE_ENROLAMIENTO",
                                          ruta_archivo=archivo.ruta_relativa,
                                          sha256=archivo.sha256, tamano_bytes=archivo.tamano_bytes,
                                          enrolamiento=enrolamiento)
    instancia = servicios.crear_instancia(persona, InstanciaControl.Tipo.MANUAL)
    token, _ = tokens.reemplazar(instancia)
    IntentoVerificacion.objects.create(token=token, run_ok=True, latitud=-33.45, longitud=-70.66,
                                       precision_metros=10, distancia_metros=20,
                                       dentro_geocerca=True, finalizado_en=timezone.now())
    return persona, imagen


def ejecutar(*args):
    salida = io.StringIO()
    call_command("suprimir_biometria", *args, stdout=salida)
    return salida.getvalue()


def test_sin_confirmar_no_elimina_nada(datos_persona, settings):
    persona, imagen = persona_con_datos(datos_persona, "11.111.111-1")
    assert "Imágenes: 1. Ubicaciones exactas: 1." in ejecutar("--run", "11111111-1",
                                                              "--motivo", "Prueba de supresión")
    imagen.refresh_from_db()
    assert imagen.eliminada_en is None
    assert (settings.BIOMETRIA_ROOT / imagen.ruta_archivo).exists()


def test_supresion_de_una_persona(datos_persona, settings):
    persona, imagen = persona_con_datos(datos_persona, "11.111.111-1")
    otra, ajena = persona_con_datos(datos_persona, "22.222.222-2")
    ejecutar("--run", "11.111.111-1", "--motivo", "Retiró su consentimiento", "--confirmar")
    imagen.refresh_from_db()
    ajena.refresh_from_db()
    assert imagen.eliminada_en is not None and ajena.eliminada_en is None
    assert not (settings.BIOMETRIA_ROOT / imagen.ruta_archivo).exists()
    assert (settings.BIOMETRIA_ROOT / ajena.ruta_archivo).exists()
    intento = IntentoVerificacion.objects.get(token__instancia__persona=persona)
    assert (intento.latitud, intento.longitud, intento.precision_metros) == (None, None, None)
    assert intento.distancia_metros == 20 and intento.dentro_geocerca is True  # evidencia
    assert IntentoVerificacion.objects.get(token__instancia__persona=otra).latitud is not None
    registro = Auditoria.objects.get(accion="suprimir_biometria")
    assert registro.entidad_id == str(persona.pk)
    assert registro.detalle["motivo"] == "Retiró su consentimiento"


def test_cierre_del_piloto_elimina_todo(datos_persona):
    persona_con_datos(datos_persona, "11.111.111-1")
    persona_con_datos(datos_persona, "22.222.222-2")
    ejecutar("--todas", "--motivo", "Cierre del piloto", "--confirmar")
    assert not ImagenCifrada.objects.filter(eliminada_en__isnull=True).exists()
    assert not IntentoVerificacion.objects.filter(latitud__isnull=False).exists()
    assert "Imágenes: 0" in ejecutar("--todas", "--motivo", "Segunda pasada")


@pytest.mark.parametrize("args,mensaje", [
    (["--run", "11.111.111-1", "--motivo", "x"], "motivo"),
    (["--run", "12.345.678-9", "--motivo", "Prueba de supresión"], "inválido"),
    (["--run", "99.999.999-9", "--motivo", "Prueba de supresión"], "No hay una persona"),
])
def test_errores(db, args, mensaje):
    with pytest.raises(CommandError, match=mensaje):
        ejecutar(*args)
