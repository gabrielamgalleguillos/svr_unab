"""Maquetas navegables de los Sprints 2 y 3, con datos ficticios.

Solo muestran cómo se verán las pantallas: no leen ni escriben en la base de datos y ningún
botón ejecuta acciones reales. Se reemplazarán por las vistas definitivas en cada sprint.
"""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from . import datos

PANTALLAS = [
    # (sprint, nombre de la URL, título, ícono, descripción, historias del backlog)
    ("Sprint 2", "verificacion", "Verificación desde el celular", "fa-mobile-screen",
     "Lo que ve la persona: mensaje con el enlace, RUN, ubicación, selfie y «Proceso completado».",
     "S2-02 a S2-06"),
    ("Sprint 2", "lanzar", "Lanzar verificación", "fa-paper-plane",
     "El funcionario envía el enlace a todas las personas o a una muestra aleatoria.", "S2-01, S2-08"),
    ("Sprint 2", "envios", "Bitácora de envíos", "fa-list-check",
     "Cada intento por WhatsApp, SMS o correo, con la tasa de entrega del OE2.", "S2-07, S2-09, S2-10"),
    ("Sprint 3", "priorizado", "Listado priorizado", "fa-ranking-star",
     "Casos clasificados en prioridad alta, media y baja, con la regla que los generó.",
     "S3-01, S3-02, S3-07"),
    ("Sprint 3", "mapa", "Mapa de fiscalización", "fa-map-location-dot",
     "Domicilios, geocercas y última ubicación reportada, coloreados por prioridad.", "S3-03"),
    ("Sprint 3", "visita", "Registrar visita presencial", "fa-clipboard-check",
     "Resultado de la fiscalización en terreno, que queda como evidencia.", "S3-04"),
    ("Sprint 3", "revision", "Revisión manual", "fa-user-check",
     "Resolver los casos en que la comparación facial falló dentro del domicilio.", "S3-06"),
    ("Sprint 3", "indicadores", "Indicadores", "fa-chart-line",
     "Cumplimiento diario, alertas por tipo y reducción de visitas a cumplidores (OE3).", "S3-05"),
]


def _contexto(pantalla, **extra):
    actual = next(p for p in PANTALLAS if p[1] == pantalla)
    return {"pantallas": PANTALLAS, "actual": actual, **extra}


@login_required
def indice(request):
    return render(request, "maquetas/indice.html", {"pantallas": PANTALLAS})


def verificacion(request):
    """Pantalla pública (la persona controlada no tiene cuenta), igual que el enrolamiento."""
    caso = datos.casos()[0]
    return render(request, "maquetas/verificacion.html",
                  {"caso": caso, "primer_nombre": caso["nombre"].split()[0].title()})


@login_required
def lanzar(request):
    casos = datos.casos()
    comunas = sorted({c["comuna"] for c in casos})
    return render(request, "maquetas/lanzar.html",
                  _contexto("lanzar", total=len(casos), comunas=comunas))


@login_required
def envios(request):
    entregadas = sum(1 for _, _, intentos in datos.ENVIOS
                     if any(estado in ("ENTREGADO", "LEIDO") for *_, estado, _ in intentos))
    filas = [{"nombre": n, "tipo": t, "intentos": i} for n, t, i in datos.ENVIOS]
    return render(request, "maquetas/envios.html", _contexto(
        "envios", filas=filas, notificadas=len(filas), entregadas=entregadas,
        tasa=round(100 * entregadas / len(filas)),
        intentos=sum(len(f["intentos"]) for f in filas)))


@login_required
def priorizado(request):
    casos = datos.casos()
    return render(request, "maquetas/priorizado.html", _contexto(
        "priorizado", casos=casos, conteo=datos.resumen(casos),
        comunas=sorted({c["comuna"] for c in casos})))


@login_required
def mapa(request):
    casos = datos.casos()
    return render(request, "maquetas/mapa.html",
                  _contexto("mapa", casos=casos, conteo=datos.resumen(casos)))


@login_required
def visita(request):
    return render(request, "maquetas/visita.html", _contexto("visita", caso=datos.casos()[0]))


@login_required
def revision(request):
    caso = next(c for c in datos.casos() if c["resultado"] == "ALERTA_BIOMETRIA")
    return render(request, "maquetas/revision.html", _contexto("revision", caso=caso))


@login_required
def indicadores(request):
    # Reducción de visitas a cumplidores (OE3) = 1 − visitas a cumplidores con SVR
    #                                             / visitas a cumplidores sin SVR.
    # Sin SVR se visita a todas las personas; con SVR solo a las alertas, y algunas de esas
    # visitas resultan ser cumplidores (persona presente en el domicilio).
    visitas_sin_svr = sum(datos.VERIFICADOS) + sum(datos.ALERTAS)
    cumplidores_sin_svr = sum(datos.VERIFICADOS) + 9
    cumplidores_con_svr = 9
    reduccion = round(100 * (1 - cumplidores_con_svr / cumplidores_sin_svr))
    total = sum(datos.VERIFICADOS) + sum(datos.ALERTAS)
    return render(request, "maquetas/indicadores.html", _contexto(
        "indicadores",
        graficos={"dias": datos.DIAS, "verificados": datos.VERIFICADOS, "alertas": datos.ALERTAS,
                  "tipos": list(datos.ALERTAS_POR_TIPO), "cantidades": list(datos.ALERTAS_POR_TIPO.values())},
        cumplimiento=round(100 * sum(datos.VERIFICADOS) / total), instancias=total,
        visitas_sin_svr=visitas_sin_svr, visitas_con_svr=sum(datos.ALERTAS),
        cumplidores_con_svr=cumplidores_con_svr, cumplidores_sin_svr=cumplidores_sin_svr,
        reduccion=reduccion))
