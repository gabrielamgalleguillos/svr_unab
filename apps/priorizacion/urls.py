from django.urls import path

from . import views

app_name = "priorizacion"

urlpatterns = [
    path("", views.listado, name="listado"),
    path("exportar.csv", views.exportar, name="exportar"),
    path("mapa/", views.mapa, name="mapa"),
    path("visitas/", views.visitas, name="visitas"),
    path("visitas/nueva/<int:persona_pk>/", views.visita_nueva, name="visita_nueva"),
    path("visitas/<int:pk>/editar/", views.visita_editar, name="visita_editar"),
    path("revision/", views.revisiones, name="revisiones"),
    path("revision/<int:pk>/", views.revision, name="revision"),
    path("indicadores/", views.indicadores, name="indicadores"),
]
