from django.contrib import admin

from .models import Clasificacion, VisitaPresencial


@admin.register(Clasificacion)
class ClasificacionAdmin(admin.ModelAdmin):
    list_display = ("creado_en", "instancia", "resultado", "prioridad", "regla_codigo")
    list_filter = ("prioridad", "resultado", "regla_codigo")


@admin.register(VisitaPresencial)
class VisitaPresencialAdmin(admin.ModelAdmin):
    list_display = ("fecha_visita", "persona", "funcionario", "resultado")
    list_filter = ("resultado",)
