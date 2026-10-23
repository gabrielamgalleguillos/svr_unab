from decimal import Decimal
from unittest import mock

import pytest
from django.urls import reverse

from apps.personas import geocodificacion, importacion
from apps.personas.models import LoteImportacion, MovimientoPersona, PersonaControlada

ENCABEZADO = ";".join(importacion.COLUMNAS)
FILA_OK = ("12.345.678-5;Ana;Ficticia;+56912345678;;Reclusión nocturna;22:00;06:00;"
           "01-11-2026;01-11-2027;WhatsApp;Av. Libertador 1058;Santiago;Metropolitana;80")
FILA_OK_2 = ("11.111.112-K;Luis;Prueba;+56987654321;luis@svr.test;remision condicional;20:00;"
             "23:00;2026-11-01;2027-11-01;sms;Compañía 1140;Santiago;Metropolitana;")
FILA_RUN_MALO = ("12.345.678-9;Mal;Run;+56912345678;;Reclusión nocturna;22:00;06:00;"
                 "01-11-2026;01-11-2027;;Calle 1;Santiago;;")

UBICACION = geocodificacion.Ubicacion(Decimal("-33.44"), Decimal("-70.65"), "ALTA", "x", {})


def csv_bytes(*filas, codificacion="utf-8-sig"):
    return "\n".join([ENCABEZADO, *filas]).encode(codificacion)


@pytest.fixture
def nominatim():
    with mock.patch.object(geocodificacion, "geocodificar", return_value=UBICACION) as m:
        yield m


def test_lee_punto_y_coma_con_tildes_en_latin1():
    filas = importacion.leer_csv(csv_bytes(FILA_OK, codificacion="latin-1"))
    assert filas[0]["nombres"] == "Ana"
    assert filas[0]["tipo_pena"] == "Reclusión nocturna"


def test_lee_comas():
    contenido = (",".join(importacion.COLUMNAS) + "\n" + FILA_OK.replace(";", ",")).encode()
    assert importacion.leer_csv(contenido)[0]["comuna"] == "Santiago"


@pytest.mark.parametrize("contenido,mensaje", [
    (b"", "vacío"),
    (b"run;nombres\n1;2", "Faltan columnas"),
    (ENCABEZADO.encode(), "no tiene filas"),
    (b"x" * (importacion.MAX_BYTES + 1), "1 MB"),
], ids=["vacio", "sin_columnas", "sin_filas", "muy_grande"])
def test_archivo_invalido(contenido, mensaje):
    with pytest.raises(importacion.ErrorArchivo, match=mensaje):
        importacion.leer_csv(contenido)


def test_conversion_de_valores():
    fila = importacion.leer_csv(csv_bytes(FILA_OK_2))[0]
    datos = importacion.a_datos_formulario(fila)
    assert datos["tipo_pena"] == "REMISION_CONDICIONAL"
    assert datos["canal_preferido"] == "SMS"
    assert datos["fecha_inicio_pena"] == "2026-11-01"
    assert datos["radio_metros"] == "100"  # valor por defecto


def test_validar_detecta_errores_y_duplicados(db):
    filas = importacion.leer_csv(csv_bytes(FILA_OK, FILA_RUN_MALO, FILA_OK))
    validas, errores = importacion.validar(filas)
    assert [v["fila"] for v in validas] == [2]
    assert {e["fila"] for e in errores} == {3, 4}
    assert "RUN" in errores[0]["motivo"]
    assert errores[1]["motivo"] == "RUN repetido dentro del archivo."


def test_procesar_lote_da_de_alta_con_evidencia(admin_casos, nominatim):
    lote = importacion.crear_lote("personas.csv", csv_bytes(FILA_OK, FILA_OK_2, FILA_RUN_MALO),
                                  admin_casos)
    assert (lote.total_filas, lote.rechazadas, len(lote.filas_pendientes)) == (3, 1, 2)
    importacion.procesar_lote(lote.pk)
    lote.refresh_from_db()
    assert lote.estado == "TERMINADO"
    assert (lote.aceptadas, lote.rechazadas, lote.porcentaje) == (2, 1, 100)
    assert lote.filas_pendientes == []  # no se guardan datos más de lo necesario
    assert nominatim.call_count == 2
    persona = PersonaControlada.objects.get(run="12345678-5")
    assert persona.domicilio_vigente.radio_metros == 80
    movimiento = persona.movimientos.get()
    assert movimiento.tipo == MovimientoPersona.Tipo.ALTA_CSV
    assert movimiento.lote_importacion == lote


def test_direccion_no_encontrada_queda_rechazada(admin_casos):
    lote = importacion.crear_lote("personas.csv", csv_bytes(FILA_OK), admin_casos)
    with mock.patch.object(geocodificacion, "geocodificar", return_value=None):
        importacion.procesar_lote(lote.pk)
    lote.refresh_from_db()
    assert (lote.aceptadas, lote.rechazadas) == (0, 1)
    assert "No se encontró la dirección" in lote.errores[0]["motivo"]
    assert not PersonaControlada.objects.exists()


def test_run_registrado_mientras_esperaba_en_cola(admin_casos, nominatim):
    lote = importacion.crear_lote("a.csv", csv_bytes(FILA_OK), admin_casos)
    otro = importacion.crear_lote("b.csv", csv_bytes(FILA_OK), admin_casos)
    importacion.procesar_lote(lote.pk)
    importacion.procesar_lote(otro.pk)
    otro.refresh_from_db()
    assert otro.rechazadas == 1
    assert "Ya existe" in otro.errores[0]["motivo"]
    assert PersonaControlada.objects.count() == 1


def test_vista_importar_encola_y_muestra_progreso(client, admin_casos):
    from django.core.files.uploadedfile import SimpleUploadedFile
    client.force_login(admin_casos)
    with mock.patch.object(importacion, "encolar") as encolar:
        respuesta = client.post(reverse("personas:importar"),
                                {"archivo": SimpleUploadedFile("p.csv", csv_bytes(FILA_OK))})
    lote = LoteImportacion.objects.get()
    assert respuesta.status_code == 302
    encolar.assert_called_once_with(lote)
    estado = client.get(reverse("personas:lote_estado", args=[lote.pk])).json()
    assert estado == {"estado": "EN_COLA", "total": 1, "aceptadas": 0, "rechazadas": 0,
                      "porcentaje": 0}


def test_vista_importar_rechaza_archivo_invalido(client, admin_casos):
    from django.core.files.uploadedfile import SimpleUploadedFile
    client.force_login(admin_casos)
    respuesta = client.post(reverse("personas:importar"),
                            {"archivo": SimpleUploadedFile("p.csv", b"a;b\n1;2")}, follow=True)
    assert "Faltan columnas" in respuesta.content.decode()
    assert not LoteImportacion.objects.exists()


def test_plantilla_y_permisos(client, admin_casos, carabinero):
    client.force_login(carabinero)
    assert client.get(reverse("personas:importar")).status_code == 403
    client.force_login(admin_casos)
    respuesta = client.get(reverse("personas:plantilla"))
    contenido = respuesta.content.decode("utf-8-sig")
    assert contenido.startswith(";".join(importacion.COLUMNAS))
    # la fila de ejemplo de la plantilla debe ser válida
    validas, errores = importacion.validar(importacion.leer_csv(respuesta.content))
    assert len(validas) == 1 and not errores
