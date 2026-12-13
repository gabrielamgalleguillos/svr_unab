"""Manuales de usuario en PDF, uno por rol.

Los PDF se generan con ``python manage.py generar_manuales`` (imprime el HTML con Edge o Chrome
sin interfaz, herramientas ya instaladas en el equipo) y quedan en ``docs/manuales``. La pantalla
de Ayuda entrega a cada usuario solo el manual de su rol.
"""
import shutil
import subprocess
import tempfile
from pathlib import Path

from django.conf import settings
from django.template.loader import render_to_string

from . import roles

CARPETA = Path(settings.BASE_DIR) / "docs" / "manuales"

PERSONA = ("manuales/_persona.html", "Lo que ve la persona controlada")
ADMIN = ("manuales/_admin_casos.html", "Administrador de casos")
CARABINEROS = ("manuales/_carabineros.html", "Funcionario de Carabineros")

# clave: (archivo PDF, título del rol, capítulos en orden)
MANUALES = {
    "responsable": ("manual_responsable_del_sistema.pdf", "Responsable del sistema",
                    [("manuales/_responsable.html", "Responsable del sistema"), ADMIN, CARABINEROS,
                     PERSONA]),
    "admin_casos": ("manual_administrador_de_casos.pdf", "Administrador de casos",
                    [ADMIN, PERSONA]),
    "carabineros": ("manual_funcionario_de_carabineros.pdf", "Funcionario de Carabineros",
                    [CARABINEROS, PERSONA]),
}

# Instructivo para la persona controlada: público, se entrega al enrolar
INSTRUCTIVO = "persona"
ARCHIVO_INSTRUCTIVO = "instructivo_persona_controlada.pdf"

NAVEGADORES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]


def rol_manual(usuario):
    """Clave del manual que corresponde al usuario, o None si no tiene rol."""
    if usuario.is_superuser:
        return "responsable"
    if roles.tiene_rol(usuario, roles.ADMIN_CASOS):
        return "admin_casos"
    if roles.tiene_rol(usuario, roles.CARABINEROS):
        return "carabineros"
    return None


def ruta_pdf(clave):
    if clave == INSTRUCTIVO:
        return CARPETA / ARCHIVO_INSTRUCTIVO
    return CARPETA / MANUALES[clave][0]


def html(clave):
    if clave == INSTRUCTIVO:
        plantilla, titulo, capitulos = "manuales/instructivo.html", "", []
    else:
        plantilla = "manuales/manual.html"
        _, titulo, capitulos = MANUALES[clave]
    return render_to_string(plantilla, {
        "titulo_rol": titulo, "capitulos": capitulos,
        "horas_enrolamiento": settings.ENROLAMIENTO_HORAS_VALIDEZ,
        "tolerancia": settings.TOLERANCIA_MINUTOS, "horas_enlace": settings.TOKEN_HORAS_EXPIRACION,
        "intentos_run": settings.RUN_MAX_INTENTOS, "bloqueo_run": settings.RUN_MINUTOS_BLOQUEO,
        "intentos_selfie": settings.BIOMETRIA_MAX_INTENTOS,
        "reintento": settings.NOTIFICACION_REINTENTO_MINUTOS,
        "precision_gps": settings.GPS_PRECISION_MAX_METROS,
    })


def navegador():
    for ruta in NAVEGADORES:
        if Path(ruta).exists():
            return ruta
    return shutil.which("msedge") or shutil.which("chrome")


def generar(clave, ejecutable=None):
    """Imprime el manual del rol a PDF y devuelve su ruta."""
    ejecutable = ejecutable or navegador()
    if not ejecutable:
        raise RuntimeError("No se encontró Edge ni Chrome para imprimir el PDF.")
    CARPETA.mkdir(parents=True, exist_ok=True)
    destino = ruta_pdf(clave)
    with tempfile.TemporaryDirectory() as tmp:
        fuente = Path(tmp) / "manual.html"
        fuente.write_text(html(clave), encoding="utf-8")
        subprocess.run([ejecutable, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        f"--user-data-dir={Path(tmp) / 'perfil'}", f"--print-to-pdf={destino}",
                        fuente.as_uri()],
                       check=True, timeout=120, capture_output=True)
    if not destino.exists() or destino.stat().st_size == 0:
        raise RuntimeError(f"El navegador no generó {destino.name}.")
    return destino
