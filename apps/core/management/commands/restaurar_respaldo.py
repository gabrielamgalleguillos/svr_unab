"""QA-05: prueba de restauración de un respaldo en una base vacía.

1. Crea la base indicada (nunca la del sistema) y carga el volcado.
2. Compara las filas de cada tabla con el manifiesto.
3. Comprueba que cada imagen respaldada está íntegra (SHA-256 del manifiesto) y que se descifra con
   la clave actual y coincide con el hash registrado en la base restaurada.
4. Con --eliminar, borra la base al terminar.

El usuario de la base necesita permisos sobre la base de prueba, por ejemplo (como root):
  GRANT ALL PRIVILEGES ON `svr_restauracion`.* TO 'svr_app'@'localhost';

Uso: manage.py restaurar_respaldo respaldos/2026-12-07_120000 --base svr_restauracion --eliminar
"""
import hashlib
import json
import subprocess
from pathlib import Path

import pymysql
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core import cifrado

from .respaldar import MYSQL_BIN, argumentos_conexion, entorno_mysql, sha256

PROTEGIDAS = {"svr_db", "test_svr_db", "mysql", "information_schema", "performance_schema"}


def conectar(base=None):
    bd = settings.DATABASES["default"]
    return pymysql.connect(host=bd["HOST"], port=int(bd["PORT"]), user=bd["USER"],
                           password=bd["PASSWORD"], database=base, charset="utf8mb4")


class Command(BaseCommand):
    help = "Restaura un respaldo en una base vacía y verifica datos e imágenes (QA-05)."

    def add_arguments(self, parser):
        parser.add_argument("carpeta")
        parser.add_argument("--base", required=True, help="Base de prueba, p. ej. svr_restauracion")
        parser.add_argument("--eliminar", action="store_true",
                            help="Borra la base de prueba al terminar")

    def handle(self, *args, **opciones):
        base = opciones["base"]
        if base in PROTEGIDAS or base == settings.DATABASES["default"]["NAME"]:
            raise CommandError(f"La base {base} está protegida: use una base de prueba.")
        carpeta = Path(opciones["carpeta"])
        manifiesto = json.loads((carpeta / "manifiesto.json").read_text(encoding="utf-8"))
        volcado = carpeta / manifiesto["volcado"]["archivo"]
        if sha256(volcado) != manifiesto["volcado"]["sha256"]:
            raise CommandError("El volcado no coincide con su SHA-256: el respaldo está alterado.")

        try:
            with conectar() as c, c.cursor() as cursor:
                cursor.execute(f"SHOW DATABASES LIKE %s", [base])
                if cursor.fetchone():
                    raise CommandError(f"La base {base} ya existe; la prueba exige una base vacía.")
                cursor.execute(f"CREATE DATABASE `{base}` CHARACTER SET utf8mb4 "
                               "COLLATE utf8mb4_unicode_ci")
        except CommandError:
            raise
        except Exception as error:
            # Django carga PyMySQL como MySQLdb y quedan dos copias de sus clases de error:
            # se reconoce por el nombre en vez de por la clase.
            if type(error).__name__ not in ("OperationalError", "ProgrammingError"):
                raise
            raise CommandError(f"No se pudo crear la base {base}: {error.args[-1]}. "
                               "¿Tiene permisos el usuario? (ver la ayuda del comando)") from error

        errores = []
        try:
            with volcado.open("rb") as entrada:
                proceso = subprocess.run([str(MYSQL_BIN / "mysql.exe"), *argumentos_conexion(),
                                          base], stdin=entrada, stderr=subprocess.PIPE,
                                         env=entorno_mysql())
            if proceso.returncode != 0:
                raise CommandError("mysql falló: " + proceso.stderr.decode(errors="replace"))

            with conectar(base) as c, c.cursor() as cursor:
                for tabla, esperadas in manifiesto["filas"].items():
                    cursor.execute(f"SELECT COUNT(*) FROM `{tabla}`")
                    obtenidas = cursor.fetchone()[0]
                    if obtenidas != esperadas:
                        errores.append(f"{tabla}: {obtenidas} filas (se esperaban {esperadas})")
                cursor.execute("SELECT ruta_archivo, sha256 FROM biometria_imagencifrada "
                               "WHERE eliminada_en IS NULL")
                registradas = dict(cursor.fetchall())

            respaldadas = carpeta / "almacen_biometrico"
            for relativa, esperado in manifiesto["imagenes"].items():
                if sha256(respaldadas / relativa) != esperado:
                    errores.append(f"Imagen alterada en el respaldo: {relativa}")
            for ruta, hash_registrado in registradas.items():
                archivo = respaldadas / ruta
                if not archivo.exists():
                    errores.append(f"Falta en el respaldo la imagen {ruta}")
                    continue
                try:
                    datos = cifrado.descifrar(archivo.read_bytes())
                except Exception:
                    errores.append(f"No se pudo descifrar {ruta} con la clave actual")
                    continue
                if hashlib.sha256(datos).hexdigest() != hash_registrado:
                    errores.append(f"El contenido de {ruta} no coincide con su hash")
        finally:
            if opciones["eliminar"]:
                with conectar() as c, c.cursor() as cursor:
                    cursor.execute(f"DROP DATABASE IF EXISTS `{base}`")

        tablas, filas = len(manifiesto["filas"]), sum(manifiesto["filas"].values())
        if errores:
            raise CommandError("La restauración no está completa:\n- " + "\n- ".join(errores))
        self.stdout.write(self.style.SUCCESS(
            f"Restauración correcta en {base}: {tablas} tablas y {filas} filas iguales al "
            f"manifiesto; {len(registradas)} imágenes íntegras y descifradas con la clave actual."
            + (" Base de prueba eliminada." if opciones["eliminar"] else "")))
