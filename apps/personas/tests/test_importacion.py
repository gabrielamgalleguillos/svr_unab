import io
from datetime import date, datetime, time
from decimal import Decimal
from unittest import mock

import pytest
from django.urls import reverse

from apps.personas import geocodificacion, importacion
from apps.personas.models import LoteImportacion, MovimientoPersona, PersonaControlada

FILA_OK = ("12.345.678-5;Ana;Ficticia;+56912345678;;22:00;06:00;"
           "01-11-2026;01-11-2027;WhatsApp;Av. Libertador 1058;Santiago;Metropolitana;80")
FILA_OK_2 = ("11.111.112-K;Luis;Prueba;+56987654321;luis@svr.test;20:00;"
             "23:00;2026-11-01;2027-11-01;sms;Compañía 1140;Santiago;Metropolitana;")
FILA_RUN_MALO = ("12.345.678-9;Mal;Run;+56912345678;;22:00;06:00;"
                 "01-11-2026;01-11-2027;;Calle 1;Santiago;;")

UBICACION = geocodificacion.Ubicacion(Decimal("-33.44"), Decimal("-70.65"), "ALTA", "x", {})


def xlsx(*filas, encabezado=None):
    """Planilla .xlsx en memoria; cada fila puede ser una lista o un texto separado por «;»."""
    from openpyxl import Workbook
    libro = Workbook()
    hoja = libro.active
    hoja.append(encabezado or importacion.COLUMNAS)
    for fila in filas:
        hoja.append(fila.split(";") if isinstance(fila, str) else list(fila))
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


@pytest.fixture
def nominatim():
    with mock.patch.object(geocodificacion, "geocodificar", return_value=UBICACION) as m:
        yield m


def test_lee_celdas_con_formato_de_excel():
    """Fechas, horas y teléfonos que Excel guardó como fecha, hora o número."""
    fila = ["12.345.678-5", "Ana", "Ficticia", 56912345678, None, time(22, 0), time(6, 0),
            datetime(2026, 11, 1), date(2027, 11, 1), "WhatsApp", "Av. Libertador 1058",
            "Santiago", "Metropolitana", 80]
    leida = importacion.leer_excel(xlsx(fila))[0]
    assert (leida["telefono"], leida["hora_inicio"], leida["fecha_inicio"], leida["radio"]) ==         ("+56912345678", "22:00", "01-11-2026", "80")


@pytest.mark.parametrize("contenido,mensaje", [
    (b"run;nombres\n1;2", "no es una planilla Excel"),
    (xlsx(encabezado=["run", "nombres"]), "Faltan columnas"),
    (xlsx(), "no tiene filas"),
    (b"x" * (importacion.MAX_BYTES + 1), "1 MB"),
], ids=["csv", "sin_columnas", "sin_filas", "muy_grande"])
def test_archivo_invalido(contenido, mensaje):
    with pytest.raises(importacion.ErrorArchivo, match=mensaje):
        importacion.leer_excel(contenido)


def test_conversion_de_valores():
    fila = importacion.leer_excel(xlsx(FILA_OK_2))[0]
    datos = importacion.a_datos_formulario(fila)
    assert datos["canal_preferido"] == "SMS"
    assert datos["fecha_inicio_pena"] == "2026-11-01"
    assert datos["radio_metros"] == "100"  # valor por defecto


def test_validar_detecta_errores_y_duplicados(db):
    filas = importacion.leer_excel(xlsx(FILA_OK, FILA_RUN_MALO, FILA_OK))
    validas, errores = importacion.validar(filas)
    assert [v["fila"] for v in validas] == [2]
    assert {e["fila"] for e in errores} == {3, 4}
    assert "RUN" in errores[0]["motivo"]
    assert errores[1]["motivo"] == "RUN repetido dentro del archivo."


def test_procesar_lote_da_de_alta_con_evidencia(admin_casos, nominatim):
    lote = importacion.crear_lote("personas.xlsx", xlsx(FILA_OK, FILA_OK_2, FILA_RUN_MALO),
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
    lote = importacion.crear_lote("personas.xlsx", xlsx(FILA_OK), admin_casos)
    with mock.patch.object(geocodificacion, "geocodificar", return_value=None):
        importacion.procesar_lote(lote.pk)
    lote.refresh_from_db()
    assert (lote.aceptadas, lote.rechazadas) == (0, 1)
    assert "No se encontró la dirección" in lote.errores[0]["motivo"]
    assert not PersonaControlada.objects.exists()


def test_run_registrado_mientras_esperaba_en_cola(admin_casos, nominatim):
    lote = importacion.crear_lote("a.xlsx", xlsx(FILA_OK), admin_casos)
    otro = importacion.crear_lote("b.xlsx", xlsx(FILA_OK), admin_casos)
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
                                {"archivo": SimpleUploadedFile("p.xlsx", xlsx(FILA_OK))})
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
    assert "planilla Excel (.xlsx)" in respuesta.content.decode()
    assert not LoteImportacion.objects.exists()


def test_plantilla_y_permisos(client, admin_casos, carabinero):
    client.force_login(carabinero)
    assert client.get(reverse("personas:importar")).status_code == 403
    client.force_login(admin_casos)
    respuesta = client.get(reverse("personas:plantilla"))
    assert respuesta["Content-Disposition"].endswith('plantilla_personas.xlsx"')
    assert importacion.leer_excel(respuesta.content)[0].keys() >= set(importacion.COLUMNAS)
    # la fila de ejemplo de la plantilla debe ser válida
    validas, errores = importacion.validar(importacion.leer_excel(respuesta.content))
    assert len(validas) == 1 and not errores


def test_rechaza_penas_fuera_del_alcance(db):
    """Solo reclusión parcial nocturna: una columna tipo_pena con otra pena se rechaza."""
    filas = importacion.leer_excel(xlsx(
        FILA_OK + ";Reclusión parcial nocturna", FILA_OK_2 + ";remision condicional",
        encabezado=importacion.COLUMNAS + ["tipo_pena"]))
    validas, errores = importacion.validar(filas)
    assert [v["fila"] for v in validas] == [2]
    assert errores[0]["motivo"] == importacion.MOTIVO_FUERA_DE_ALCANCE


def test_alta_queda_como_reclusion_parcial_nocturna_con_horario_legal(db):
    from apps.personas.forms import PersonaForm
    form = PersonaForm()
    assert "tipo_pena" not in form.fields
    assert form.initial["hora_inicio_control"] == "22:00"
    assert PersonaControlada.TipoPena.labels == ["Reclusión parcial nocturna"]
