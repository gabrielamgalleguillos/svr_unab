from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("personas/", include("apps.personas.urls")),
    path("", include("apps.biometria.urls")),
    path("", include("apps.core.urls")),
]
