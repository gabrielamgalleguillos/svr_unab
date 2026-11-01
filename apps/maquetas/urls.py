from django.urls import path

from . import views

app_name = "maquetas"

urlpatterns = [
    path("", views.indice, name="indice"),
    # Sprint 0: ambiente base y acceso
    path("ingreso/", views.ingreso, name="ingreso"),
    path("panel/", views.panel, name="panel"),
    path("accesos/", views.accesos, name="accesos"),
    # Sprint 1: personas y enrolamiento
    path("personas/", views.personas, name="personas"),
    path("personas/nueva/", views.persona_nueva, name="persona_nueva"),
    path("importar/", views.importar, name="importar"),
    path("ficha/", views.ficha, name="ficha"),
    path("enlace/", views.enlace, name="enlace"),
    path("enrolamiento/", views.enrolamiento, name="enrolamiento"),
    # Sprint 2: verificación y notificación
    path("verificacion/", views.verificacion, name="verificacion"),
    path("lanzar/", views.lanzar, name="lanzar"),
    path("envios/", views.envios, name="envios"),
    # Sprint 3: priorización y fiscalización
    path("priorizado/", views.priorizado, name="priorizado"),
    path("mapa/", views.mapa, name="mapa"),
    path("visita/", views.visita, name="visita"),
    path("revision/", views.revision, name="revision"),
    path("indicadores/", views.indicadores, name="indicadores"),
]
