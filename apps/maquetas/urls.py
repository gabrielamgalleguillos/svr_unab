from django.urls import path

from . import views

app_name = "maquetas"

urlpatterns = [
    path("", views.indice, name="indice"),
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
