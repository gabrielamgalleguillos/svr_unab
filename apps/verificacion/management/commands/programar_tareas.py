from django.core.management.base import BaseCommand
from django_q.models import Schedule

NOMBRE = "svr-revision-de-controles"
DISPONIBILIDAD = "svr-monitor-disponibilidad"  # P-02

TAREAS = {
    NOMBRE: "apps.verificacion.tareas.revisar",
    DISPONIBILIDAD: "apps.reportes.disponibilidad.chequear",
}


class Command(BaseCommand):
    help = ("Registra en django-q2 las tareas que corren cada minuto: la revisión de controles "
            "y el monitor de disponibilidad.")

    def handle(self, *args, **opciones):
        for nombre, funcion in TAREAS.items():
            _, creada = Schedule.objects.update_or_create(
                name=nombre,
                defaults={"func": funcion, "schedule_type": Schedule.MINUTES, "minutes": 1,
                          "repeats": -1})
            self.stdout.write(f"{nombre}: {'creada' if creada else 'actualizada'}")
