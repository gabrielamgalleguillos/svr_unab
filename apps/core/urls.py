from django.contrib.auth import views as auth_views
from django.urls import path

from . import usuarios, views

app_name = "core"

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("ingresar/", views.LoginView.as_view(), name="login"),
    path("salir/", auth_views.LogoutView.as_view(), name="logout"),
    path("salud/", views.salud, name="salud"),
    path("ayuda/", views.ayuda, name="ayuda"),
    path("ayuda/manual/", views.manual_ver, name="manual_ver"),
    path("ayuda/manual.pdf", views.manual_pdf, name="manual_pdf"),
    path("instructivo.pdf", views.instructivo_pdf, name="instructivo_pdf"),
    path("administracion/usuarios/", usuarios.lista, name="usuarios"),
    path("administracion/usuarios/nuevo/", usuarios.nuevo, name="usuario_nuevo"),
    path("administracion/usuarios/<int:pk>/", usuarios.editar, name="usuario_editar"),
    path("administracion/usuarios/<int:pk>/clave/", usuarios.clave, name="usuario_clave"),
]
