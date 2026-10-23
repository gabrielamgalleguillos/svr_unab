"""Carga masiva de personas desde CSV (historia S1-02).

1. Al subir el archivo se valida cada fila con los mismos formularios del alta manual.
2. Las filas válidas quedan en el lote y una tarea de django-q2 las geocodifica
   (1 solicitud por segundo) y las da de alta con la misma evidencia que el alta manual.
"""
import csv
import io
import logging
import unicodedata
from datetime import datetime

from django.db import transaction
from django.utils import timezone

from . import servicios
from .forms import DomicilioForm, PersonaForm
from .models import LoteImportacion, MovimientoPersona, PersonaControlada

logger = logging.getLogger(__name__)

COLUMNAS = ["run", "nombres", "apellidos", "telefono", "email", "tipo_pena", "hora_inicio",
            "hora_fin", "fecha_inicio", "fecha_fin", "canal", "direccion", "comuna", "region",
            "radio"]
OBLIGATORIAS = {"run", "nombres", "apellidos", "telefono", "tipo_pena", "hora_inicio",
                "hora_fin", "fecha_inicio", "fecha_fin", "direccion", "comuna", "region"}
MAX_FILAS = 500
MAX_BYTES = 1024 * 1024

EJEMPLO = ["11.111.111-1", "Persona", "De Prueba", "+56900000000", "", "Reclusión nocturna",
           "22:00", "06:00", "01-11-2026", "01-11-2027", "WhatsApp",
           "Avenida Libertador Bernardo O'Higgins 1058", "Santiago", "Metropolitana", "100"]


class ErrorArchivo(Exception):
    """El archivo completo no se puede procesar (formato, tamaño o columnas)."""


def _sin_tildes(texto: str) -> str:
    normal = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in normal if not unicodedata.combining(c)).strip().lower()


TIPOS_PENA = {
    "remision condicional": PersonaControlada.TipoPena.REMISION_CONDICIONAL,
    "remision_condicional": PersonaControlada.TipoPena.REMISION_CONDICIONAL,
    "reclusion nocturna": PersonaControlada.TipoPena.RECLUSION_NOCTURNA,
    "reclusion_nocturna": PersonaControlada.TipoPena.RECLUSION_NOCTURNA,
}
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


def leer_csv(contenido: bytes) -> list[dict]:
    if len(contenido) > MAX_BYTES:
        raise ErrorArchivo("El archivo supera 1 MB.")
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = contenido.decode("latin-1")  # CSV guardado por Excel en Windows
    primera_linea = texto.splitlines()[0] if texto.strip() else ""
    separador = ";" if primera_linea.count(";") > primera_linea.count(",") else ","
    lector = csv.DictReader(io.StringIO(texto), delimiter=separador)
    if not lector.fieldnames:
        raise ErrorArchivo("El archivo está vacío.")
    lector.fieldnames = [_sin_tildes(c) for c in lector.fieldnames]
    faltantes = OBLIGATORIAS - set(lector.fieldnames)
    if faltantes:
        raise ErrorArchivo("Faltan columnas: " + ", ".join(sorted(faltantes)) +
                           ". Descargue la plantilla para ver el formato.")
    filas = [f for f in lector if any((v or "").strip() for v in f.values())]
    if not filas:
        raise ErrorArchivo("El archivo no tiene filas con datos.")
    if len(filas) > MAX_FILAS:
        raise ErrorArchivo(f"El archivo tiene {len(filas)} filas; el máximo es {MAX_FILAS}.")
    return filas


def a_datos_formulario(fila: dict) -> dict:
    """Convierte una fila del CSV a los campos de PersonaForm y DomicilioForm."""
    v = {k: (fila.get(k) or "").strip() for k in COLUMNAS}
    return {
        "run": v["run"], "nombres": v["nombres"], "apellidos": v["apellidos"],
        "telefono": v["telefono"], "email": v["email"],
        "tipo_pena": TIPOS_PENA.get(_sin_tildes(v["tipo_pena"]), v["tipo_pena"].upper()),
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
        if not (form.is_valid() & form_dom.is_valid()):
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
    filas = leer_csv(contenido)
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


def plantilla_csv() -> str:
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=";")
    escritor.writerow(COLUMNAS)
    escritor.writerow(EJEMPLO)
    return "﻿" + salida.getvalue()  # BOM para que Excel lea bien las tildes
