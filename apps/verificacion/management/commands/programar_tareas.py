from django.core.management.base import BaseCommand
from django_q.models import Schedule

NOMBRE = "svr-revision-de-controles"


class Command(BaseCommand):
    help = "Registra en django-q2 la revisión de controles, que corre cada minuto."

    def handle(self, *args, **opciones):
        _, creada = Schedule.objects.update_or_create(
            name=NOMBRE,
            defaults={"func": "apps.verificacion.tareas.revisar",
                      "schedule_type": Schedule.MINUTES, "minutes": 1, "repeats": -1})
        self.stdout.write(f"{NOMBRE}: {'creada' if creada else 'actualizada'}")
