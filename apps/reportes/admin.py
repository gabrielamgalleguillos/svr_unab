from django.contrib import admin

from .models import ChequeoDisponibilidad


@admin.register(ChequeoDisponibilidad)
class ChequeoDisponibilidadAdmin(admin.ModelAdmin):
    list_display = ("creado_en", "url", "codigo_http", "latencia_ms", "ok")
    list_filter = ("ok",)
