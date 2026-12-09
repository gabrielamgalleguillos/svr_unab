from django.contrib import admin
from django.urls import include, path, reverse_lazy
from django.views.generic import RedirectView

urlpatterns = [
    # QA-03: el admin de Django no tiene su propio ingreso; usa el del sistema (con límite de
    # intentos y registro de accesos). Sigue exigiendo una cuenta de superusuario.
    path("admin/login/", RedirectView.as_view(url=reverse_lazy("core:login"), query_string=True)),
    path("admin/", admin.site.urls),
    path("personas/", include("apps.personas.urls")),
    path("priorizacion/", include("apps.priorizacion.urls")),
    path("reportes/", include("apps.reportes.urls")),
    path("maquetas/", include("apps.maquetas.urls")),
    path("", include("apps.biometria.urls")),
    path("", include("apps.verificacion.urls")),
    path("", include("apps.core.urls")),
]
