from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError

from apps.core.roles import PERMISOS


class Command(BaseCommand):
    help = "Crea (o actualiza) los grupos de roles y sus permisos. Se puede ejecutar varias veces."

    def handle(self, *args, **options):
        for nombre_grupo, permisos in PERMISOS.items():
            grupo, creado = Group.objects.get_or_create(name=nombre_grupo)
            objetos = []
            for app_label, codename in permisos:
                try:
                    objetos.append(Permission.objects.get(content_type__app_label=app_label,
                                                          codename=codename))
                except Permission.DoesNotExist:
                    raise CommandError(f"No existe el permiso {app_label}.{codename}; "
                                       "¿se ejecutó migrate?")
            grupo.permissions.set(objetos)
            estado = "creado" if creado else "actualizado"
            self.stdout.write(self.style.SUCCESS(f"Grupo «{nombre_grupo}» {estado} "
                                                 f"con {len(objetos)} permisos."))
