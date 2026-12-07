"""QA-06 (Ley 21.719): supresión de los datos biométricos y de las ubicaciones exactas.

Cumple lo que promete el consentimiento: «al finalizar [el piloto], las imágenes se eliminan de
forma segura», y atiende una solicitud de supresión o el retiro del consentimiento de una persona.

- Cada archivo cifrado se sobrescribe con bytes aleatorios antes de borrarse; la fila queda con
  `eliminada_en` para conservar la trazabilidad (hash, tipo y fecha), sin la imagen.
- Se borran la latitud, la longitud y la precisión de cada verificación. Se conservan la distancia
  y si estaba dentro de la geocerca, que son la evidencia de la clasificación.
- Sin --confirmar solo informa lo que haría.

Uso:
  manage.py suprimir_biometria --run 12.345.678-5 --motivo "Retiró su consentimiento" --confirmar
  manage.py suprimir_biometria --todas --motivo "Cierre del piloto" --confirmar
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.biometria.models import ImagenCifrada
from apps.core import auditoria, cifrado
from apps.core.run import normalizar_run
from apps.personas.models import PersonaControlada
from apps.verificacion.models import IntentoVerificacion


class Command(BaseCommand):
    help = "Elimina de forma segura las imágenes biométricas y las ubicaciones exactas."

    def add_arguments(self, parser):
        alcance = parser.add_mutually_exclusive_group(required=True)
        alcance.add_argument("--run", help="RUN de la persona (solicitud de supresión)")
        alcance.add_argument("--todas", action="store_true", help="Todas (cierre del piloto)")
        parser.add_argument("--motivo", required=True, help="Queda en la auditoría")
        parser.add_argument("--confirmar", action="store_true",
                            help="Sin esta opción solo se informa lo que se eliminaría")

    def handle(self, *args, **opciones):
        motivo = opciones["motivo"].strip()
        if len(motivo) < 5:
            raise CommandError("Indique un motivo (al menos 5 caracteres).")
        imagenes = ImagenCifrada.objects.filter(eliminada_en__isnull=True)
        intentos = IntentoVerificacion.objects.filter(latitud__isnull=False)
        objeto = None
        if opciones["run"]:
            try:
                run = normalizar_run(opciones["run"])
            except ValueError as error:
                raise CommandError(str(error)) from error
            objeto = PersonaControlada.objects.filter(run=run).first()
            if objeto is None:
                raise CommandError(f"No hay una persona con el RUN {opciones['run']}.")
            imagenes = imagenes.filter(Q(enrolamiento__persona=objeto)
                                       | Q(intento__token__instancia__persona=objeto))
            intentos = intentos.filter(token__instancia__persona=objeto)

        n_imagenes, n_ubicaciones = imagenes.count(), intentos.count()
        alcance = f"la persona {objeto.run}" if objeto else "todas las personas"
        self.stdout.write(f"Alcance: {alcance}. Imágenes: {n_imagenes}. "
                          f"Ubicaciones exactas: {n_ubicaciones}.")
        if not opciones["confirmar"]:
            self.stdout.write("No se eliminó nada. Repita con --confirmar para hacerlo.")
            return

        ahora, sin_archivo = timezone.now(), 0
        with transaction.atomic():
            for imagen in imagenes.select_for_update():
                if not cifrado.eliminar_seguro(imagen.ruta_archivo):
                    sin_archivo += 1
                imagen.eliminada_en = ahora
                imagen.save(update_fields=["eliminada_en"])
            intentos.update(latitud=None, longitud=None, precision_metros=None)
            detalle = {"motivo": motivo, "imagenes": n_imagenes, "ubicaciones": n_ubicaciones,
                       "archivos_no_encontrados": sin_archivo}
            if objeto is not None:
                auditoria.registrar(None, "suprimir_biometria", objeto, detalle)
            else:
                from apps.core.models import Auditoria
                Auditoria.objects.create(accion="suprimir_biometria", entidad="todas",
                                         detalle=detalle)
        self.stdout.write(self.style.SUCCESS(
            f"Eliminadas {n_imagenes} imágenes y {n_ubicaciones} ubicaciones exactas "
            f"({sin_archivo} archivos ya no estaban en disco)."))
