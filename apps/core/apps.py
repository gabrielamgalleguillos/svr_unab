from django.apps import AppConfig

# QA-02: el servidor de Django (runserver), que atiende el piloto detrás del túnel, deja solo 10
# conexiones en espera; con 20 personas verificando a la vez rechazaba las demás. Se amplía la cola.
COLA_DE_CONEXIONES = 128


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    verbose_name = "Núcleo y seguridad"

    def ready(self):
        from django.core.servers.basehttp import WSGIServer
        WSGIServer.request_queue_size = COLA_DE_CONEXIONES
