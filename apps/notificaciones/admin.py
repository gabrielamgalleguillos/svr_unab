from django.contrib import admin

from apps.verificacion.models import InstanciaControl

from . import servicios
from .models import EnvioNotificacion


@admin.register(EnvioNotificacion)
class EnvioNotificacionAdmin(admin.ModelAdmin):
    """Bitácora de solo lectura, con la tasa de entrega de OE2 (S2-10)."""

    change_list_template = "admin/notificaciones/envionotificacion/change_list.html"
    list_display = ("actualizado_en", "instancia", "canal", "numero_intento", "estado",
                    "destino_enmascarado", "error")
    list_filter = ("canal", "estado")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        contexto = {"entrega": servicios.tasa_entrega(InstanciaControl.objects.all()),
                    **(extra_context or {})}
        return super().changelist_view(request, extra_context=contexto)
