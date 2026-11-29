"""Envío del enlace con respaldo entre canales y métrica de entrega (OE2, flujo 2)."""
from django.db.models import Q
from django.utils import timezone

from . import canales
from .models import EnvioNotificacion as Envio

ENTREGADO = Q(envios__estado__in=[Envio.Estado.ENTREGADO, Envio.Estado.LEIDO]) | Q(
    # SMTP no informa la entrega final: lo aceptado por el servidor se cuenta como entregado
    envios__canal=Envio.Canal.CORREO, envios__estado=Envio.Estado.ENVIADO)
EN_TRANSITO = [Envio.Estado.EN_COLA, Envio.Estado.ENVIADO]
ORDEN = [Envio.Canal.WHATSAPP, Envio.Canal.SMS, Envio.Canal.CORREO]


def enmascarar(destino: str) -> str:
    """La bitácora no guarda el teléfono ni el correo completos."""
    if "@" in destino:
        usuario, dominio = destino.split("@", 1)
        return f"{usuario[:1]}***@{dominio}"[:60]
    return f"{destino[:4]}****{destino[-4:]}"


def destinos(persona) -> list[tuple[str, str]]:
    """Canales de la persona, con su canal preferido primero."""
    direccion = {Envio.Canal.WHATSAPP: persona.telefono, Envio.Canal.SMS: persona.telefono,
                 Envio.Canal.CORREO: persona.email}
    orden = sorted(ORDEN, key=lambda c: c != persona.canal_preferido)
    return [(c, direccion[c]) for c in orden if direccion[c]]


def enviar_por_canal(instancia, token, canal: str, destino: str, mensaje: str):
    """Un intento por un canal; queda registrado en la bitácora aunque falle."""
    proveedor = canales.obtener(canal)
    resultado = (proveedor.enviar(destino, mensaje) if proveedor
                 else canales.ResultadoEnvio(False, Envio.Estado.FALLIDO,
                                             error="Canal sin configurar"))
    Envio.objects.create(
        instancia=instancia, token=token, canal=canal,
        destino_enmascarado=enmascarar(destino),
        numero_intento=instancia.envios.filter(canal=canal).count() + 1,
        estado=resultado.estado, id_externo=resultado.id_externo, error=resultado.error,
        enviado_en=timezone.now())
    return resultado


def enviar_enlace(instancia, token, mensaje: str) -> bool:
    """Prueba cada canal hasta el primero que acepte el mensaje; cada intento queda registrado."""
    for canal, destino in destinos(instancia.persona):
        if enviar_por_canal(instancia, token, canal, destino, mensaje).ok:
            return True
    return False


def actualizar_estado(envio: Envio) -> None:
    """Consulta al proveedor si un envío en tránsito ya se entregó."""
    proveedor = canales.obtener(envio.canal)
    estado = proveedor.consultar_estado(envio.id_externo) if proveedor and envio.id_externo else None
    if not estado or estado == envio.estado:
        return
    envio.estado = estado
    campos = ["estado", "actualizado_en"]
    if estado in (Envio.Estado.ENTREGADO, Envio.Estado.LEIDO) and not envio.entregado_en:
        envio.entregado_en = timezone.now()
        campos.append("entregado_en")
    envio.save(update_fields=campos)


def tasa_entrega(instancias) -> dict:
    """Tasa = instancias con al menos un envío entregado / instancias notificadas (S2-10)."""
    notificadas = instancias.filter(envios__isnull=False).distinct().count()
    entregadas = instancias.filter(ENTREGADO).distinct().count()
    return {"notificadas": notificadas, "entregadas": entregadas,
            "tasa": round(100 * entregadas / notificadas, 1) if notificadas else None}
