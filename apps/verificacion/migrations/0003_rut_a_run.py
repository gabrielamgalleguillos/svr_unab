from django.db import migrations


def renombrar_eventos(apps, schema_editor):
    apps.get_model("verificacion", "EventoSeguridad").objects.filter(
        tipo="RUT_BLOQUEO").update(tipo="RUN_BLOQUEO")


def revertir_eventos(apps, schema_editor):
    apps.get_model("verificacion", "EventoSeguridad").objects.filter(
        tipo="RUN_BLOQUEO").update(tipo="RUT_BLOQUEO")


class Migration(migrations.Migration):
    """Se usa el término RUN en lugar de RUT; se conservan los datos."""

    dependencies = [
        ("verificacion", "0002_enrolamiento"),
    ]

    operations = [
        migrations.RenameField("token", "intentos_rut", "intentos_run"),
        migrations.RenameField("intentoverificacion", "rut_ok", "run_ok"),
        migrations.RunPython(renombrar_eventos, revertir_eventos),
    ]
