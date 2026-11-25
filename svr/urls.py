from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("personas/", include("apps.personas.urls")),
    path("priorizacion/", include("apps.priorizacion.urls")),
    path("maquetas/", include("apps.maquetas.urls")),
    path("", include("apps.biometria.urls")),
    path("", include("apps.verificacion.urls")),
    path("", include("apps.core.urls")),
]
