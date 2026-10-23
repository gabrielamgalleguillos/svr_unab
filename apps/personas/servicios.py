"""Reglas de negocio del flujo 5: alta, edición y baja de personas controladas.

Las usan tanto los formularios como la carga masiva por CSV, para que ambos
caminos dejen exactamente la misma evidencia.
"""
from django.db import transaction

from apps.core import auditoria

from . import geocodificacion
from .models import Domicilio, MovimientoPersona, PersonaControlada


class ErrorGeocodificacion(Exception):
    """No se pudo ubicar la dirección: debe marcarse a mano en el mapa."""


def resolver_ubicacion(datos_domicilio: dict) -> dict:
    """Completa latitud, longitud, fuente y precisión. Geocodifica solo si faltan coordenadas."""
    datos = dict(datos_domicilio)
    if datos.get("latitud") is not None and datos.get("longitud") is not None:
        datos.setdefault("fuente_geocodificacion", Domicilio.Fuente.MANUAL)
        datos.setdefault("precision_geocodificacion", Domicilio.Precision.ALTA)
        return datos
    ubicacion = geocodificacion.geocodificar(datos["direccion_texto"], datos["comuna"],
                                             datos.get("region", ""))
    if ubicacion is None:
        raise ErrorGeocodificacion(
            "No se encontró la dirección. Ubíquela manualmente en el mapa.")
    datos.update(latitud=ubicacion.latitud, longitud=ubicacion.longitud,
                 fuente_geocodificacion=Domicilio.Fuente.NOMINATIM,
                 precision_geocodificacion=ubicacion.precision,
                 respuesta_nominatim=ubicacion.respuesta)
    return datos


def _campos_domicilio(datos: dict) -> dict:
    campos = {f.name for f in Domicilio._meta.get_fields()}
    return {k: v for k, v in datos.items() if k in campos}


@transaction.atomic
def dar_de_alta(persona: PersonaControlada, datos_domicilio: dict, usuario, *,
                tipo=MovimientoPersona.Tipo.ALTA_MANUAL, lote=None, request=None):
    datos = resolver_ubicacion(datos_domicilio)
    persona.creado_por = usuario
    persona.actualizado_por = usuario
    persona.save()
    domicilio = Domicilio.objects.create(persona=persona, creado_por=usuario,
                                         **_campos_domicilio(datos))
    MovimientoPersona.objects.create(
        persona=persona, tipo=tipo, usuario=usuario, lote_importacion=lote,
        detalle={"domicilio_id": domicilio.pk,
                 "precision": domicilio.precision_geocodificacion})
    auditoria.registrar(usuario, "alta", persona, {"tipo": tipo}, request)
    return persona


@transaction.atomic
def editar(persona: PersonaControlada, cambios_persona: list[str], datos_domicilio: dict,
           usuario, *, request=None):
    """Guarda la persona y, si cambió el domicilio, crea uno nuevo conservando el historial."""
    persona.actualizado_por = usuario
    persona.save()
    actual = persona.domicilio_vigente
    nuevo = None
    if actual is None or _domicilio_cambio(actual, datos_domicilio):
        datos = resolver_ubicacion(datos_domicilio)
        if actual is not None:
            actual.vigente = False
            actual.save(update_fields=["vigente"])
        nuevo = Domicilio.objects.create(persona=persona, creado_por=usuario,
                                         **_campos_domicilio(datos))
    detalle = {"campos": cambios_persona}
    if nuevo is not None:
        detalle["domicilio_nuevo"] = nuevo.pk
        detalle["domicilio_anterior"] = actual.pk if actual else None
    MovimientoPersona.objects.create(persona=persona, tipo=MovimientoPersona.Tipo.EDICION,
                                     usuario=usuario, detalle=detalle)
    auditoria.registrar(usuario, "edicion", persona, detalle, request)
    return persona


def _domicilio_cambio(actual: Domicilio, datos: dict) -> bool:
    def igual(guardado, nuevo):  # se guardan en mayúsculas: se compara sin distinguir
        return (guardado or "").strip().upper() == (nuevo or "").strip().upper()

    if (not igual(actual.direccion_texto, datos["direccion_texto"])
            or not igual(actual.comuna, datos["comuna"])
            or not igual(actual.region, datos.get("region"))
            or actual.radio_metros != datos["radio_metros"]):
        return True
    lat, lon = datos.get("latitud"), datos.get("longitud")
    return lat is not None and (lat != actual.latitud or lon != actual.longitud)


@transaction.atomic
def dar_de_baja(persona: PersonaControlada, motivo: str, usuario, *, request=None):
    """Baja lógica: la persona y toda su evidencia se conservan."""
    persona.estado = PersonaControlada.Estado.BAJA
    persona.actualizado_por = usuario
    persona.save(update_fields=["estado", "actualizado_por", "actualizado_en"])
    MovimientoPersona.objects.create(persona=persona, tipo=MovimientoPersona.Tipo.BAJA,
                                     usuario=usuario, detalle={"motivo": motivo})
    auditoria.registrar(usuario, "baja", persona, {"motivo": motivo}, request)
