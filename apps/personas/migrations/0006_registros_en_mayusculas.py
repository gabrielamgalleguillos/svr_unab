from django.db import migrations


def a_mayusculas(apps, schema_editor):
    """Lleva a mayúsculas los registros creados antes de la regla (el correo, a minúsculas)."""
    Persona = apps.get_model("personas", "PersonaControlada")
    Domicilio = apps.get_model("personas", "Domicilio")
    for p in Persona.objects.all():
        Persona.objects.filter(pk=p.pk).update(nombres=p.nombres.upper(),
                                               apellidos=p.apellidos.upper(),
                                               email=(p.email or "").lower())
    for d in Domicilio.objects.all():
        Domicilio.objects.filter(pk=d.pk).update(direccion_texto=d.direccion_texto.upper(),
                                                 comuna=d.comuna.upper(),
                                                 region=(d.region or "").upper())


class Migration(migrations.Migration):

    dependencies = [
        ("personas", "0005_fuente_photon"),
    ]

    operations = [
        migrations.RunPython(a_mayusculas, migrations.RunPython.noop),
    ]
