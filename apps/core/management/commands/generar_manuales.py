"""Genera los manuales de usuario en PDF (uno por rol) y el instructivo de la persona controlada."""
from django.core.management.base import BaseCommand

from apps.core import manuales


class Command(BaseCommand):
    help = "Genera en docs/manuales los manuales por rol y el instructivo de la persona controlada."

    def handle(self, *args, **opciones):
        for clave in [*manuales.MANUALES, manuales.INSTRUCTIVO]:
            ruta = manuales.generar(clave)
            self.stdout.write(f"{ruta.name}: {ruta.stat().st_size // 1024} KB")
