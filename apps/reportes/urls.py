from django.urls import path

from . import views

app_name = "reportes"

urlpatterns = [
    path("disponibilidad/", views.vista_disponibilidad, name="disponibilidad"),
    path("metricas/", views.vista_metricas, name="metricas"),
]
