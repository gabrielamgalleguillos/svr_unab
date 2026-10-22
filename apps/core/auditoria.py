from .middleware import ip_cliente
from .models import Auditoria


def registrar(request, accion: str, objeto, detalle: dict | None = None) -> Auditoria:
    """Deja constancia de quién hizo qué cambio y cuándo."""
    return Auditoria.objects.create(
        usuario=request.user if request.user.is_authenticated else None,
        accion=accion,
        entidad=objeto._meta.label,
        entidad_id=str(objeto.pk),
        detalle=detalle or {},
        ip=ip_cliente(request),
    )
