"""Carga masiva de personas desde una planilla Excel .xlsx (historia S1-02).

1. Al subir el archivo se valida cada fila con los mismos formularios del alta manual.
2. Las filas válidas quedan en el lote y una tarea de django-q2 las geocodifica
   (1 solicitud por segundo) y las da de alta con la misma evidencia que el alta manual.
"""
import io
import logging
import unicodedata
import zipfile
from datetime import date, datetime, time

from django.db import transaction
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.datavalidation import DataValidation

from . import servicios
from .forms import DomicilioForm, PersonaForm
from .models import LoteImportacion, MovimientoPersona, PersonaControlada

logger = logging.getLogger(__name__)

COLUMNAS = ["run", "nombres", "apellidos", "telefono", "email", "hora_inicio",
            "hora_fin", "fecha_inicio", "fecha_fin", "canal", "direccion", "comuna", "region",
            "radio"]
OBLIGATORIAS = {"run", "nombres", "apellidos", "telefono", "hora_inicio",
                "hora_fin", "fecha_inicio", "fecha_fin", "direccion", "comuna", "region"}
MAX_FILAS = 500
MAX_BYTES = 1024 * 1024

EJEMPLO = ["11.111.111-1", "Persona", "De Prueba", "+56900000000", "",
           "22:00", "06:00", "01-11-2026", "01-11-2027", "WhatsApp",
           "Avenida Libertador Bernardo O'Higgins 1058", "Santiago", "Metropolitana", "100"]


class ErrorArchivo(Exception):
    """El archivo completo no se puede procesar (formato, tamaño o columnas)."""


def _sin_tildes(texto: str) -> str:
    normal = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in normal if not unicodedata.combining(c)).strip().lower()


# Única pena del alcance. Una columna «tipo_pena» de archivos antiguos se acepta si dice
# reclusión (parcial) nocturna; cualquier otra pena se rechaza.
TIPOS_ACEPTADOS = {"", "reclusion nocturna", "reclusion_nocturna", "reclusion parcial nocturna",
                   "reclusion_parcial_nocturna"}
MOTIVO_FUERA_DE_ALCANCE = ("Solo se registran personas en reclusión parcial nocturna; la remisión "
                           "condicional la controla Gendarmería y queda fuera del alcance.")
CANALES = {"whatsapp": "WHATSAPP", "sms": "SMS", "correo": "CORREO", "email": "CORREO",
           "correo electronico": "CORREO"}


def _fecha_iso(valor: str) -> str:
    """Acepta 31-12-2026, 31/12/2026 o 2026-12-31. Si no calza, la devuelve tal cual
    para que el formulario informe el error."""
    for formato in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(valor.strip(), formato).date().isoformat()
        except ValueError:
            continue
    return valor


def _texto(valor, columna: str = "") -> str:
    """Celda de Excel a texto: fechas como 31-12-2026, horas como 22:00 y números sin decimales."""
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.strftime("%H:%M") if columna.startswith("hora") else valor.strftime("%d-%m-%Y")
    if isinstance(valor, date):
        return valor.strftime("%d-%m-%Y")
    if isinstance(valor, time):
        return valor.strftime("%H:%M")
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    if isinstance(valor, int) and columna == "telefono":
        return "+" + str(valor)  # Excel borra el «+» si la celda quedó como número
    return str(valor).strip()


def leer_excel(contenido: bytes) -> list[dict]:
    """Lee la primera hoja de un .xlsx. La primera fila con datos es el encabezado."""
    if len(contenido) > MAX_BYTES:
        raise ErrorArchivo("El archivo supera 1 MB.")
    try:
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except (zipfile.BadZipFile, InvalidFileException, KeyError, OSError, ValueError):
        raise ErrorArchivo("El archivo no es una planilla Excel válida (.xlsx). "
                           "Descargue la plantilla y guárdela como libro de Excel.")
    try:
        filas_hoja = [f for f in libro.worksheets[0].iter_rows(values_only=True)
                      if any(v not in (None, "") for v in f)]
    finally:
        libro.close()
    if not filas_hoja:
        raise ErrorArchivo("El archivo está vacío.")
    encabezado = [_sin_tildes(str(c or "")) for c in filas_hoja[0]]
    faltantes = OBLIGATORIAS - set(encabezado)
    if faltantes:
        raise ErrorArchivo("Faltan columnas: " + ", ".join(sorted(faltantes)) +
                           ". Descargue la plantilla para ver el formato.")
    filas = [{col: _texto(v, col) for col, v in zip(encabezado, f) if col}
             for f in filas_hoja[1:]]
    if not filas:
        raise ErrorArchivo("El archivo no tiene filas con datos.")
    if len(filas) > MAX_FILAS:
        raise ErrorArchivo(f"El archivo tiene {len(filas)} filas; el máximo es {MAX_FILAS}.")
    return filas


def a_datos_formulario(fila: dict) -> dict:
    """Convierte una fila de la planilla a los campos de PersonaForm y DomicilioForm."""
    v = {k: (fila.get(k) or "").strip() for k in COLUMNAS}
    return {
        "run": v["run"], "nombres": v["nombres"], "apellidos": v["apellidos"],
        "telefono": v["telefono"], "email": v["email"],
        "hora_inicio_control": v["hora_inicio"], "hora_fin_control": v["hora_fin"],
        "fecha_inicio_pena": _fecha_iso(v["fecha_inicio"]),
        "fecha_fin_pena": _fecha_iso(v["fecha_fin"]),
        "canal_preferido": CANALES.get(_sin_tildes(v["canal"]), "WHATSAPP"),
        "direccion_texto": v["direccion"], "comuna": v["comuna"], "region": v["region"],
        "radio_metros": v["radio"] or "100",
    }


def _errores_formulario(*formularios) -> str:
    mensajes = []
    for form in formularios:
        for campo, errores in form.errors.items():
            nombre = form.fields[campo].label if campo in form.fields else "Fila"
            mensajes.append(f"{nombre}: {' '.join(errores)}")
    return "; ".join(mensajes)


def validar(filas: list[dict]) -> tuple[list[dict], list[dict]]:
    """Devuelve (filas válidas, errores). Los números de fila cuentan el encabezado como fila 1."""
    validas, errores, runs = [], [], set()
    for numero, fila in enumerate(filas, start=2):
        datos = a_datos_formulario(fila)
        form, form_dom = PersonaForm(datos), DomicilioForm(datos)
        if _sin_tildes(fila.get("tipo_pena") or "") not in TIPOS_ACEPTADOS:
            errores.append({"fila": numero, "run": datos["run"],
                            "motivo": MOTIVO_FUERA_DE_ALCANCE})
        elif not (form.is_valid() & form_dom.is_valid()):
            errores.append({"fila": numero, "run": datos["run"],
                            "motivo": _errores_formulario(form, form_dom)})
        elif form.cleaned_data["run"] in runs:
            errores.append({"fila": numero, "run": datos["run"],
                            "motivo": "RUN repetido dentro del archivo."})
        else:
            runs.add(form.cleaned_data["run"])
            validas.append({"fila": numero, "datos": datos})
    return validas, errores


def crear_lote(nombre_archivo: str, contenido: bytes, usuario) -> LoteImportacion:
    filas = leer_excel(contenido)
    validas, errores = validar(filas)
    return LoteImportacion.objects.create(
        archivo_nombre=nombre_archivo[:255], usuario=usuario, total_filas=len(filas),
        rechazadas=len(errores), errores=errores, filas_pendientes=validas,
        estado=LoteImportacion.Estado.EN_COLA if validas else LoteImportacion.Estado.TERMINADO,
        terminado_en=None if validas else timezone.now(),
    )


def encolar(lote: LoteImportacion) -> None:
    from django_q.tasks import async_task
    async_task("apps.personas.importacion.procesar_lote", lote.pk,
               task_name=f"lote-importacion-{lote.pk}")


def procesar_lote(lote_id: int) -> None:
    """Tarea de django-q2: geocodifica y da de alta cada fila pendiente."""
    lote = LoteImportacion.objects.get(pk=lote_id)
    if lote.estado == LoteImportacion.Estado.TERMINADO:
        return
    lote.estado = LoteImportacion.Estado.PROCESANDO
    lote.save(update_fields=["estado"])
    try:
        for pendiente in list(lote.filas_pendientes):
            _procesar_fila(lote, pendiente)
        lote.estado = LoteImportacion.Estado.TERMINADO
    except Exception:
        logger.exception("Error inesperado procesando el lote %s", lote_id)
        lote.estado = LoteImportacion.Estado.ERROR
    lote.filas_pendientes = []
    lote.terminado_en = timezone.now()
    lote.save(update_fields=["estado", "filas_pendientes", "terminado_en"])


def _procesar_fila(lote: LoteImportacion, pendiente: dict) -> None:
    datos, numero = pendiente["datos"], pendiente["fila"]
    form, form_dom = PersonaForm(datos), DomicilioForm(datos)
    motivo = None
    if not (form.is_valid() & form_dom.is_valid()):  # p. ej. el RUN se registró mientras tanto
        motivo = _errores_formulario(form, form_dom)
    else:
        try:
            servicios.dar_de_alta(form.save(commit=False), form_dom.cleaned_data, lote.usuario,
                                  tipo=MovimientoPersona.Tipo.ALTA_CSV, lote=lote)
        except servicios.ErrorGeocodificacion:
            motivo = ("No se encontró la dirección. Agregue a la persona manualmente "
                      "y ubíquela en el mapa.")
    with transaction.atomic():
        lote.refresh_from_db(fields=["aceptadas", "rechazadas", "errores"])
        if motivo:
            lote.rechazadas += 1
            lote.errores = lote.errores + [{"fila": numero, "run": datos["run"], "motivo": motivo}]
        else:
            lote.aceptadas += 1
        lote.filas_pendientes = [p for p in lote.filas_pendientes if p["fila"] != numero]
        lote.save(update_fields=["aceptadas", "rechazadas", "errores", "filas_pendientes"])


INSTRUCCIONES = [
    ("run", "Obligatorio. Con o sin puntos, con guion y dígito verificador: 12.345.678-5."),
    ("nombres / apellidos", "Obligatorios."),
    ("telefono", "Obligatorio. Celular con código de país: +56912345678."),
    ("email", "Opcional. Se usa si se elige el canal correo."),
    ("hora_inicio / hora_fin", "Obligatorias. Horario de la reclusión parcial nocturna, como 22:00 y 06:00."),
    ("fecha_inicio / fecha_fin", "Obligatorias. Inicio y término de la pena, como 31-12-2026."),
    ("canal", "WhatsApp, SMS o Correo. Si se deja vacío, WhatsApp."),
    ("direccion / comuna / region", "Obligatorias. Domicilio donde se cumple la pena."),
    ("radio", "Radio de la zona permitida en metros, entre 50 y 100. Si se deja vacío, 100."),
]


def plantilla_excel() -> bytes:
    """Planilla .xlsx con el encabezado, una fila de ejemplo y una hoja de instrucciones."""
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Personas"
    hoja.append(COLUMNAS)
    hoja.append(EJEMPLO)
    relleno = PatternFill("solid", fgColor="1E3A8A")
    for celda in hoja[1]:
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = relleno
        celda.alignment = Alignment(horizontal="center")
    anchos = {"run": 14, "nombres": 18, "apellidos": 20, "telefono": 15, "email": 24,
              "direccion": 42, "comuna": 16, "region": 16}
    for i, columna in enumerate(COLUMNAS, start=1):
        letra = get_column_letter(i)
        hoja.column_dimensions[letra].width = anchos.get(columna, 13)
        for fila in range(2, MAX_FILAS + 2):  # celdas como texto: Excel no cambia fechas, horas ni el «+»
            hoja.cell(row=fila, column=i).number_format = "@"
    canal = DataValidation(type="list", formula1='"WhatsApp,SMS,Correo"', allow_blank=True)
    hoja.add_data_validation(canal)
    letra_canal = get_column_letter(COLUMNAS.index("canal") + 1)
    canal.add(f"{letra_canal}2:{letra_canal}{MAX_FILAS + 1}")
    hoja.freeze_panes = "A2"

    ayuda = libro.create_sheet("Instrucciones")
    ayuda.append(["Columna", "Cómo completarla"])
    for celda in ayuda[1]:
        celda.font = Font(bold=True)
    for fila in INSTRUCCIONES:
        ayuda.append(list(fila))
    ayuda.append([])
    ayuda.append(["", "Complete la hoja «Personas» desde la fila 2 (reemplace el ejemplo). "
                      f"Máximo {MAX_FILAS} personas por archivo."])
    ayuda.column_dimensions["A"].width = 28
    ayuda.column_dimensions["B"].width = 90

    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
