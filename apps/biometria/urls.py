from django.urls import path

from . import views

app_name = "biometria"

urlpatterns = [
    # Públicas: la persona controlada, desde su celular
    path("enrolamiento/<str:valor>/", views.pagina, name="enrolamiento"),
    path("enrolamiento/<str:valor>/consentimiento/", views.aceptar_consentimiento,
         name="consentimiento"),
    path("enrolamiento/<str:valor>/run/", views.validar_run, name="run"),
    path("enrolamiento/<str:valor>/fotos/", views.subir_fotos, name="fotos"),
    path("enrolamiento/<str:valor>/estado/", views.estado, name="estado"),
    # Internas
    path("biometria/personas/<int:persona_pk>/enlace/", views.generar_enlace, name="generar_enlace"),
    path("biometria/personas/<int:persona_pk>/enlace/enviar/", views.enviar_enlace,
         name="enviar_enlace"),
    path("biometria/imagen/<int:pk>/", views.ver_imagen, name="imagen"),
    path("biometria/enrolamientos/<int:pk>/revision/", views.resolver_revision, name="revision"),
]
