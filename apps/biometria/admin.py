from django.contrib import admin

from .models import Comparacion, Enrolamiento, ImagenCifrada


@admin.register(Enrolamiento)
class EnrolamientoAdmin(admin.ModelAdmin):
    list_display = ("persona", "estado", "iniciado_en", "duracion_segundos", "vigente")
    list_filter = ("estado", "vigente")


@admin.register(ImagenCifrada)
class ImagenCifradaAdmin(admin.ModelAdmin):
    # Solo metadatos: la imagen se ve en una vista con auditoría (Sprint 1), nunca aquí.
    list_display = ("id", "tipo", "tamano_bytes", "creado_en", "eliminada_en")
    list_filter = ("tipo",)
    readonly_fields = ("tipo", "ruta_archivo", "sha256", "tamano_bytes", "enrolamiento",
                       "intento", "eliminada_en", "creado_en")

    def has_add_permission(self, request):
        return False


@admin.register(Comparacion)
class ComparacionAdmin(admin.ModelAdmin):
    list_display = ("creado_en", "modelo", "distancia", "umbral", "coincide",
                    "antispoofing_real", "duracion_ms")
    list_filter = ("modelo", "coincide", "antispoofing_real")

    def has_change_permission(self, request, obj=None):
        return False
