from django.conf import settings
from django.db import models


class MuestraAleatoria(models.Model):
    """Selección aleatoria de personas para verificaciones sorpresa."""

    funcionario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    tamano = models.PositiveIntegerField("tamaño")
    semilla = models.CharField(max_length=40)
    criterio = models.JSONField(default=dict, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "muestra aleatoria"
        verbose_name_plural = "muestras aleatorias"


class InstanciaControl(models.Model):
    """Una obligación de verificar dentro de una ventana de tiempo."""

    class Tipo(models.TextChoices):
        DIARIA = "DIARIA", "Diaria obligatoria"
        ALEATORIA = "ALEATORIA", "Aleatoria"
        MANUAL = "MANUAL", "Manual"
        REENVIO = "REENVIO", "Reenvío"
        ENROLAMIENTO = "ENROLAMIENTO", "Enrolamiento"

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        EN_CURSO = "EN_CURSO", "En curso"
        COMPLETADA = "COMPLETADA", "Completada"
        EXPIRADA = "EXPIRADA", "Expirada"

    persona = models.ForeignKey("personas.PersonaControlada", on_delete=models.PROTECT,
                                related_name="instancias")
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    ventana_inicio = models.DateTimeField()
    ventana_fin = models.DateTimeField(help_text="Incluye la tolerancia de 30 minutos")
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    muestra = models.ForeignKey(MuestraAleatoria, null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="instancias")
    solicitada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                       on_delete=models.PROTECT)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "instancia de control"
        verbose_name_plural = "instancias de control"
        ordering = ["-ventana_inicio"]

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.persona} · {self.ventana_inicio:%d/%m %H:%M}"


class Token(models.Model):
    """Enlace de un solo uso. En la BD solo se guarda el hash SHA-256 del token."""

    class Estado(models.TextChoices):
        ACTIVO = "ACTIVO", "Activo"
        USADO = "USADO", "Usado"
        EXPIRADO = "EXPIRADO", "Expirado"
        BLOQUEADO = "BLOQUEADO", "Bloqueado"

    instancia = models.ForeignKey(InstanciaControl, on_delete=models.PROTECT,
                                  related_name="tokens")
    token_hash = models.CharField(max_length=64, unique=True)
    expira_en = models.DateTimeField()
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.ACTIVO)
    usado_en = models.DateTimeField(null=True, blank=True)
    intentos_run = models.PositiveSmallIntegerField(default=0)
    bloqueado_hasta = models.DateTimeField(null=True, blank=True)
    reemplaza_a = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "token de verificación"
        verbose_name_plural = "tokens de verificación"


class IntentoVerificacion(models.Model):
    """Lo que hizo la persona al abrir el enlace. La distancia la calcula el servidor."""

    token = models.ForeignKey(Token, on_delete=models.PROTECT, related_name="intentos")
    run_ok = models.BooleanField(default=False)
    latitud = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitud = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    precision_metros = models.FloatField(null=True, blank=True)
    distancia_metros = models.FloatField(null=True, blank=True)
    dentro_geocerca = models.BooleanField(null=True, blank=True)
    intentos_faciales = models.PositiveSmallIntegerField(default=0)
    biometria_ok = models.BooleanField(null=True, blank=True)
    procesando = models.BooleanField(default=False)       # comparación facial encolada
    revision_manual = models.BooleanField(default=False)  # tras 2 fallos; lo resuelve S3-06
    iniciado_en = models.DateTimeField(auto_now_add=True)
    finalizado_en = models.DateTimeField(null=True, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=400, blank=True)

    class Meta:
        verbose_name = "intento de verificación"
        verbose_name_plural = "intentos de verificación"


class EventoSeguridad(models.Model):
    class Tipo(models.TextChoices):
        REUSO_TOKEN = "REUSO_TOKEN", "Reutilización de enlace"
        RUN_BLOQUEO = "RUN_BLOQUEO", "Bloqueo por RUN incorrecto"
        TOKEN_INEXISTENTE = "TOKEN_INEXISTENTE", "Enlace inexistente"

    token = models.ForeignKey(Token, null=True, blank=True, on_delete=models.SET_NULL)
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=400, blank=True)
    detalle = models.JSONField(default=dict, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "evento de seguridad"
        verbose_name_plural = "eventos de seguridad"
        ordering = ["-creado_en"]
