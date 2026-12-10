"""Roles del sistema y control de acceso por rol."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

ADMIN_CASOS = "Administrador de casos"        # Carabineros, oficina de control de penas
CARABINEROS = "Funcionario de Carabineros"   # Carabineros, fiscalización en terreno

# Permisos de cada rol: (app_label, codename)
PERMISOS = {
    ADMIN_CASOS: [
        ("personas", "add_personacontrolada"),
        ("personas", "change_personacontrolada"),
        ("personas", "view_personacontrolada"),
        ("personas", "add_domicilio"),
        ("personas", "change_domicilio"),
        ("personas", "view_domicilio"),
        ("personas", "add_loteimportacion"),
        ("personas", "view_loteimportacion"),
        ("personas", "view_movimientopersona"),
        ("biometria", "view_enrolamiento"),
        ("biometria", "change_enrolamiento"),
        ("biometria", "view_comparacion"),
        ("biometria", "ver_imagen_biometrica"),
        ("verificacion", "add_instanciacontrol"),
        ("verificacion", "view_instanciacontrol"),
        ("notificaciones", "view_envionotificacion"),
        # Consulta de priorización, visitas e indicadores, y decisión de la revisión manual
        ("verificacion", "view_intentoverificacion"),
        ("priorizacion", "view_clasificacion"),
        ("priorizacion", "change_clasificacion"),
        ("priorizacion", "view_visitapresencial"),
    ],
    CARABINEROS: [
        ("personas", "view_personacontrolada"),
        ("personas", "view_domicilio"),
        ("verificacion", "add_instanciacontrol"),
        ("verificacion", "view_instanciacontrol"),
        ("verificacion", "add_muestraaleatoria"),
        ("verificacion", "view_muestraaleatoria"),
        ("verificacion", "view_intentoverificacion"),
        ("notificaciones", "view_envionotificacion"),
        ("priorizacion", "view_clasificacion"),
        ("priorizacion", "change_clasificacion"),
        ("priorizacion", "add_visitapresencial"),
        ("priorizacion", "change_visitapresencial"),  # solo las propias (S3-04)
        ("priorizacion", "view_visitapresencial"),
        # Revisión manual de verificaciones (S3-06); cada imagen vista queda auditada
        ("biometria", "view_comparacion"),
        ("biometria", "ver_imagen_biometrica"),
    ],
}


def tiene_rol(usuario, *roles: str) -> bool:
    if not usuario.is_authenticated:
        return False
    if usuario.is_superuser:
        return True
    return usuario.groups.filter(name__in=roles).exists()


def rol_requerido(*roles: str):
    """Decorador de vistas: exige sesión iniciada y alguno de los roles indicados."""
    def decorador(vista):
        @wraps(vista)
        @login_required
        def envoltura(request, *args, **kwargs):
            if not tiene_rol(request.user, *roles):
                raise PermissionDenied
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador


def nombre_rol(usuario) -> str:
    if usuario.is_superuser:
        return "Superusuario"
    grupo = usuario.groups.filter(name__in=PERMISOS.keys()).first()
    return grupo.name if grupo else "Sin rol"
