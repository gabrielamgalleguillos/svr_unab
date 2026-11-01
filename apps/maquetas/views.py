"""Maquetas navegables de los Sprints 0 a 3, con datos ficticios.

No leen ni escriben en la base de datos y ningún botón ejecuta acciones reales. Las de los
Sprints 0 y 1 reproducen pantallas que ya funcionan, para mostrarlas sin datos de personas;
las de los Sprints 2 y 3 muestran cómo se verán y se reemplazarán en cada sprint.
"""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from apps.biometria.views import _qr_svg

from . import datos

PANTALLAS = [
    # (sprint, nombre de la URL, título, ícono, descripción, historias del backlog)
    ("Sprint 0", "ingreso", "Inicio de sesión", "fa-right-to-bracket",
     "Acceso con correo y contraseña; las cuentas las crea el administrador.", "S0-06, S0-07"),
    ("Sprint 0", "panel", "Panel de control", "fa-gauge",
     "Resumen de personas, enroladas, verificados y alertas del día.", "S0-05, S0-06"),
    ("Sprint 0", "accesos", "Registro de accesos", "fa-shoe-prints",
     "Quién entró, desde qué IP, dispositivo y navegador, y con qué resultado.", "S0-07"),
    ("Sprint 1", "personas", "Personas controladas", "fa-users",
     "Listado con búsqueda por RUN o nombre y filtros por estado y pena.", "S1-01, S1-04"),
    ("Sprint 1", "persona_nueva", "Agregar persona", "fa-user-plus",
     "Alta con RUN validado y domicilio ajustable en el mapa con su geocerca.", "S1-01, S1-03"),
    ("Sprint 1", "importar", "Carga masiva por CSV", "fa-file-csv",
     "Varias personas a la vez, con el informe de filas aceptadas y rechazadas.", "S1-02"),
    ("Sprint 1", "ficha", "Ficha de la persona", "fa-id-card",
     "Datos, domicilio, comparaciones faciales, revisión manual, historial y baja.",
     "S1-04, S1-06, S1-08, S1-10, S1-11"),
    ("Sprint 1", "enlace", "Enlace de enrolamiento", "fa-qrcode",
     "Enlace de un solo uso, con código QR, que se entrega a la persona.", "S1-05"),
    ("Sprint 1", "enrolamiento", "Enrolamiento desde el celular", "fa-id-badge",
     "Consentimiento, RUN, foto de la cédula y selfie con prueba de vida.", "S1-05, S1-09"),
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

# Pantallas que se abren sin sesión y a pantalla completa (en otra pestaña desde el índice)
PUBLICAS = ["ingreso", "enrolamiento", "verificacion"]

SPRINTS = {
    # sprint: (título, ícono, clase del borde, clase del ícono)
    "Sprint 0": ("Ambiente base y acceso", "fa-server", "border-slate-500", "text-slate-600"),
    "Sprint 1": ("Personas y enrolamiento biométrico (OE1)", "fa-id-badge", "border-emerald-500",
                 "text-emerald-600"),
    "Sprint 2": ("Verificación y notificación (OE1 y OE2)", "fa-mobile-screen", "border-blue-500",
                 "text-blue-600"),
    "Sprint 3": ("Priorización y fiscalización (OE3)", "fa-ranking-star", "border-amber-500",
                 "text-amber-600"),
}


def _contexto(pantalla, **extra):
    actual = next(p for p in PANTALLAS if p[1] == pantalla)
    return {"pantallas": PANTALLAS, "publicas": PUBLICAS, "actual": actual,
            "construida": actual[0] in ("Sprint 0", "Sprint 1"), **extra}


@login_required
def indice(request):
    grupos = [(sprint, *SPRINTS[sprint], [p for p in PANTALLAS if p[0] == sprint])
              for sprint in SPRINTS]
    return render(request, "maquetas/indice.html", {"grupos": grupos, "publicas": PUBLICAS})


# --- Sprint 0 ------------------------------------------------------------------------

def ingreso(request):
    """Pública, como el login real; el botón lleva al panel de la maqueta."""
    return render(request, "maquetas/ingreso.html")


@login_required
def panel(request):
    personas = [p for p in datos.personas() if p["estado"] != "BAJA"]
    return render(request, "maquetas/panel.html", _contexto(
        "panel", personas=personas, total=len(personas),
        enroladas=sum(1 for p in personas if p["estado"] == "ACTIVA"),
        verificados=sum(1 for c in datos.casos() if c["resultado"] == "VERIFICADO"),
        alertas=sum(1 for c in datos.casos() if c["resultado"] != "VERIFICADO")))


@login_required
def accesos(request):
    return render(request, "maquetas/accesos.html", _contexto("accesos", accesos=datos.ACCESOS))


# --- Sprint 1 ------------------------------------------------------------------------

@login_required
def personas(request):
    return render(request, "maquetas/personas.html", _contexto(
        "personas", personas=[p for p in datos.personas() if p["estado"] != "BAJA"]))


@login_required
def persona_nueva(request):
    return render(request, "maquetas/persona_nueva.html", _contexto("persona_nueva"))


@login_required
def importar(request):
    return render(request, "maquetas/importar.html", _contexto(
        "importar", lote=datos.LOTE, rechazos=datos.RECHAZOS))


@login_required
def ficha(request):
    persona = next(p for p in datos.personas() if p["estado"] == "REVISION_MANUAL")
    return render(request, "maquetas/ficha.html", _contexto(
        "ficha", persona=persona, comparaciones=datos.COMPARACIONES,
        movimientos=datos.MOVIMIENTOS,
        mapa={"lat": persona["lat"], "lon": persona["lon"], "radio": persona["radio"]}))


@login_required
def enlace(request):
    persona = next(p for p in datos.personas() if p["estado"] == "PENDIENTE_ENROLAMIENTO")
    url = "https://svr.example/enrolamiento/Xk29fPq7Lm3rT8vYb1Nw/"
    return render(request, "maquetas/enlace.html",
                  _contexto("enlace", persona=persona, url=url, qr=_qr_svg(url)))


def enrolamiento(request):
    """Pública: la persona controlada no tiene cuenta."""
    persona = next(p for p in datos.personas() if p["estado"] == "PENDIENTE_ENROLAMIENTO")
    return render(request, "maquetas/enrolamiento.html", {"persona": persona})


# --- Sprint 2 ------------------------------------------------------------------------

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


# --- Sprint 3 ------------------------------------------------------------------------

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
