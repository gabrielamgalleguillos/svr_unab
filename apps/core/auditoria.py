from .middleware import ip_cliente
from .models import Auditoria


def registrar(usuario, accion: str, objeto, detalle: dict | None = None,
              request=None) -> Auditoria:
    """Deja constancia de quién hizo qué cambio y cuándo.

    `request` es opcional porque las tareas en segundo plano (p. ej. la carga CSV) no tienen uno.
    """
    return Auditoria.objects.create(
        usuario=usuario if usuario is not None and usuario.is_authenticated else None,
        accion=accion,
        entidad=objeto._meta.label,
        entidad_id=str(objeto.pk),
        detalle=detalle or {},
        ip=ip_cliente(request) if request is not None else None,
    )
