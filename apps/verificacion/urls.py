from django.urls import path

from . import views

app_name = "verificacion"

urlpatterns = [
    # Públicas: la persona controlada, desde su celular
    path("verificar/<str:valor>/", views.verificar, name="verificar"),
    path("verificar/<str:valor>/run/", views.validar_run, name="run"),
    path("verificar/<str:valor>/ubicacion/", views.ubicacion, name="ubicacion"),
    path("verificar/<str:valor>/selfie/", views.selfie, name="selfie"),
    path("verificar/<str:valor>/estado/", views.estado, name="estado"),
    # Internas
    path("verificacion/lanzar/", views.lanzar, name="lanzar"),
    path("verificacion/envios/", views.envios, name="envios"),
]
