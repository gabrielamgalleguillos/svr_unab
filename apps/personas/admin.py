from django.contrib import admin

from .models import Domicilio, LoteImportacion, MovimientoPersona, PersonaControlada


class DomicilioInline(admin.TabularInline):
    model = Domicilio
    extra = 0
    fields = ("direccion_texto", "comuna", "latitud", "longitud", "radio_metros",
              "precision_geocodificacion", "vigente")
    readonly_fields = ("latitud", "longitud", "precision_geocodificacion")


@admin.register(PersonaControlada)
class PersonaControladaAdmin(admin.ModelAdmin):
    list_display = ("rut", "nombres", "apellidos", "tipo_pena", "estado", "canal_preferido")
    list_filter = ("estado", "tipo_pena", "canal_preferido")
    search_fields = ("rut", "nombres", "apellidos")
    readonly_fields = ("creado_por", "actualizado_por", "creado_en", "actualizado_en")
    inlines = [DomicilioInline]

    def save_model(self, request, obj, form, change):
        if not change:
            obj.creado_por = request.user
        obj.actualizado_por = request.user
        super().save_model(request, obj, form, change)

    def save_formset(self, request, form, formset, change):
        for domicilio in formset.save(commit=False):
            if not domicilio.pk:
                domicilio.creado_por = request.user
            domicilio.save()
        formset.save_m2m()


@admin.register(MovimientoPersona)
class MovimientoPersonaAdmin(admin.ModelAdmin):
    list_display = ("creado_en", "persona", "tipo", "usuario")
    list_filter = ("tipo",)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(LoteImportacion)
class LoteImportacionAdmin(admin.ModelAdmin):
    list_display = ("creado_en", "archivo_nombre", "total_filas", "aceptadas", "rechazadas", "usuario")
