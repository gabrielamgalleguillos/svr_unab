from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import AccesoImagen, Auditoria, Consentimiento, RegistroAcceso, Usuario

admin.site.site_header = "SVR · Administración"
admin.site.site_title = "SVR"
admin.site.index_title = "Sistema de Verificación Remota"


class SoloLecturaAdmin(admin.ModelAdmin):
    """La evidencia no se edita ni se borra desde el admin."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    list_display = ("email", "nombre_completo", "institucion", "is_active", "last_login")
    list_filter = ("institucion", "groups", "is_active")
    search_fields = ("email", "nombre_completo", "codigo_funcionario")
    ordering = ("email",)
    fieldsets = (
        (None, {"fields": ("email", "username", "password")}),
        ("Datos del funcionario", {"fields": ("nombre_completo", "institucion", "codigo_funcionario")}),
        ("Permisos", {"fields": ("is_active", "is_staff", "is_superuser", "groups")}),
        ("Fechas", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",),
                "fields": ("email", "username", "nombre_completo", "institucion",
                           "codigo_funcionario", "groups", "password1", "password2")}),
    )


@admin.register(RegistroAcceso)
class RegistroAccesoAdmin(SoloLecturaAdmin):
    list_display = ("creado_en", "usuario", "ruta", "codigo_respuesta", "navegador",
                    "sistema_operativo", "tipo_dispositivo", "ip")
    list_filter = ("tipo_dispositivo", "navegador", "sistema_operativo")
    date_hierarchy = "creado_en"


@admin.register(Auditoria)
class AuditoriaAdmin(SoloLecturaAdmin):
    list_display = ("creado_en", "usuario", "accion", "entidad", "entidad_id", "ip")
    list_filter = ("accion", "entidad")
    date_hierarchy = "creado_en"


@admin.register(AccesoImagen)
class AccesoImagenAdmin(SoloLecturaAdmin):
    list_display = ("creado_en", "usuario", "imagen", "motivo", "ip")


@admin.register(Consentimiento)
class ConsentimientoAdmin(SoloLecturaAdmin):
    list_display = ("aceptado_en", "persona", "version_texto")
