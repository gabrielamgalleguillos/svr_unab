from django.contrib import admin

from .models import EnvioNotificacion


@admin.register(EnvioNotificacion)
class EnvioNotificacionAdmin(admin.ModelAdmin):
    list_display = ("actualizado_en", "instancia", "canal", "numero_intento", "estado",
                    "destino_enmascarado")
    list_filter = ("canal", "estado")
