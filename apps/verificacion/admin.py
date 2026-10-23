from django.contrib import admin

from .models import EventoSeguridad, InstanciaControl, IntentoVerificacion, MuestraAleatoria, Token


@admin.register(InstanciaControl)
class InstanciaControlAdmin(admin.ModelAdmin):
    list_display = ("persona", "tipo", "ventana_inicio", "ventana_fin", "estado")
    list_filter = ("tipo", "estado")
    date_hierarchy = "ventana_inicio"


@admin.register(Token)
class TokenAdmin(admin.ModelAdmin):
    list_display = ("id", "instancia", "estado", "expira_en", "intentos_run", "usado_en")
    list_filter = ("estado",)
    readonly_fields = ("token_hash",)


@admin.register(IntentoVerificacion)
class IntentoVerificacionAdmin(admin.ModelAdmin):
    list_display = ("token", "run_ok", "distancia_metros", "precision_metros",
                    "dentro_geocerca", "biometria_ok", "iniciado_en")


admin.site.register(MuestraAleatoria)
admin.site.register(EventoSeguridad)
