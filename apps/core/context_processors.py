from . import roles


def rol_usuario(request):
    usuario = getattr(request, "user", None)
    if usuario is None or not usuario.is_authenticated:
        return {}
    return {
        "rol_usuario": roles.nombre_rol(usuario),
        "es_admin_casos": roles.tiene_rol(usuario, roles.ADMIN_CASOS),
        "es_carabinero": roles.tiene_rol(usuario, roles.CARABINEROS),
    }
