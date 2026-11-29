from django.urls import path

from . import views

app_name = "personas"

urlpatterns = [
    path("", views.lista, name="lista"),
    path("nueva/", views.crear, name="crear"),
    path("geocodificar/", views.geocodificar, name="geocodificar"),
    path("sugerencias/", views.sugerencias, name="sugerencias"),
    path("importar/", views.importar, name="importar"),
    path("importar/plantilla.xlsx", views.plantilla, name="plantilla"),
    path("importar/<int:pk>/", views.lote, name="lote"),
    path("importar/<int:pk>/estado/", views.lote_estado, name="lote_estado"),
    path("<int:pk>/", views.detalle, name="detalle"),
    path("<int:pk>/editar/", views.editar, name="editar"),
    path("<int:pk>/baja/", views.baja, name="baja"),
]
