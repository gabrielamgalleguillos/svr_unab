"""QA-05: respaldo de la base de datos y de las imágenes cifradas.

Crea respaldos/AAAA-MM-DD_HHMMSS/ con:
  - svr_db.sql: volcado de la base con mysqldump (transacción consistente, utf8mb4);
  - almacen_biometrico/: copia de las imágenes, que ya están cifradas con Fernet;
  - manifiesto.json: fecha, filas por tabla y SHA-256 de cada archivo, para verificar después.

La clave de cifrado (CLAVE_CIFRADO_BIOMETRIA) NO se copia al respaldo: guardar ambas juntas anularía
el cifrado. Debe respaldarse aparte (por ejemplo, en un gestor de contraseñas). La contraseña de la
base se pasa a mysqldump por la variable MYSQL_PWD, nunca en la línea de comandos.

Uso: manage.py respaldar
"""
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone

MYSQL_BIN = Path(os.environ.get("MYSQL_BIN", r"C:\xampp\mysql\bin"))


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open("rb") as archivo:
        for bloque in iter(lambda: archivo.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def filas_por_tabla() -> dict:
    with connection.cursor() as cursor:
        tablas = connection.introspection.table_names(cursor)
        conteo = {}
        for tabla in tablas:
            cursor.execute(f"SELECT COUNT(*) FROM `{tabla}`")
            conteo[tabla] = cursor.fetchone()[0]
    return conteo


def entorno_mysql() -> dict:
    return {**os.environ, "MYSQL_PWD": settings.DATABASES["default"]["PASSWORD"]}


def argumentos_conexion() -> list[str]:
    bd = settings.DATABASES["default"]
    return [f"--host={bd['HOST']}", f"--port={bd['PORT']}", f"--user={bd['USER']}",
            "--default-character-set=utf8mb4"]


class Command(BaseCommand):
    help = "Respalda la base de datos y las imágenes cifradas (QA-05)."

    def add_arguments(self, parser):
        parser.add_argument("--destino", default=str(settings.BASE_DIR / "respaldos"))

    def handle(self, *args, **opciones):
        mysqldump = MYSQL_BIN / "mysqldump.exe"
        if not mysqldump.exists():
            mysqldump = Path(shutil.which("mysqldump") or "")
        if not mysqldump.name:
            raise CommandError(f"No se encontró mysqldump en {MYSQL_BIN}. Indique MYSQL_BIN.")

        ahora = timezone.localtime()
        carpeta = Path(opciones["destino"]) / ahora.strftime("%Y-%m-%d_%H%M%S")
        carpeta.mkdir(parents=True)
        base = settings.DATABASES["default"]["NAME"]

        volcado = carpeta / f"{base}.sql"
        with volcado.open("wb") as salida:
            proceso = subprocess.run(
                [str(mysqldump), *argumentos_conexion(), "--single-transaction", "--routines",
                 "--triggers", "--hex-blob", base],
                stdout=salida, stderr=subprocess.PIPE, env=entorno_mysql())
        if proceso.returncode != 0:
            raise CommandError("mysqldump falló: " + proceso.stderr.decode(errors="replace"))

        origen = Path(settings.BIOMETRIA_ROOT)
        imagenes = {}
        if origen.exists():
            shutil.copytree(origen, carpeta / "almacen_biometrico")
            for archivo in sorted((carpeta / "almacen_biometrico").rglob("*")):
                if archivo.is_file():
                    relativa = archivo.relative_to(carpeta / "almacen_biometrico").as_posix()
                    imagenes[relativa] = sha256(archivo)

        manifiesto = {
            "fecha": ahora.isoformat(), "base": base, "filas": filas_por_tabla(),
            "volcado": {"archivo": volcado.name, "sha256": sha256(volcado)},
            "imagenes": imagenes,
            "clave_de_cifrado": "No incluida: respaldarla aparte (CLAVE_CIFRADO_BIOMETRIA).",
        }
        (carpeta / "manifiesto.json").write_text(
            json.dumps(manifiesto, ensure_ascii=False, indent=2), encoding="utf-8")
        total = sum(manifiesto["filas"].values())
        self.stdout.write(self.style.SUCCESS(
            f"Respaldo en {carpeta}: {len(manifiesto['filas'])} tablas, {total} filas, "
            f"{len(imagenes)} imágenes cifradas."))
        self.stdout.write("Recuerde: la clave de cifrado no va en el respaldo; respáldela aparte.")
