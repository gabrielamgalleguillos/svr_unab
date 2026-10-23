from django.db import migrations


class Migration(migrations.Migration):
    """Se usa el término RUN (Rol Único Nacional) en lugar de RUT; se conserva el dato."""

    dependencies = [
        ("personas", "0002_lote_estado_y_pendientes"),
    ]

    operations = [
        migrations.RenameField("personacontrolada", "rut", "run"),
    ]
