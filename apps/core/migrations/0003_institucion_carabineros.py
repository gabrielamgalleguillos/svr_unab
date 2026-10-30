# Gendarmería no interactúa con el sistema: todas las cuentas son de Carabineros.

from django.db import migrations, models


def pasar_a_carabineros(apps, schema_editor):
    Usuario = apps.get_model("core", "Usuario")
    Usuario.objects.exclude(institucion="CARABINEROS").update(institucion="CARABINEROS")


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0002_initial'),
    ]

    operations = [
        migrations.RunPython(pasar_a_carabineros, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='usuario',
            name='institucion',
            field=models.CharField(choices=[('CARABINEROS', 'Carabineros de Chile')], default='CARABINEROS', max_length=12),
        ),
    ]
