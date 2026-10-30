from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class Usuario(AbstractUser):
    """Funcionario de Carabineros con cuenta. Inicia sesión con su correo."""

    class Institucion(models.TextChoices):
        CARABINEROS = "CARABINEROS", "Carabineros de Chile"

    email = models.EmailField("correo electrónico", unique=True)
    nombre_completo = models.CharField(max_length=150)
    institucion = models.CharField(max_length=12, choices=Institucion.choices,
                                   default=Institucion.CARABINEROS)
    codigo_funcionario = models.CharField(max_length=30, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username", "nombre_completo", "institucion"]

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"

    def __str__(self):
        return self.nombre_completo or self.email


class RegistroAcceso(models.Model):
    """Evidencia del flujo «Acceso general»: quién entró, desde qué dispositivo y navegador."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                on_delete=models.SET_NULL)
    token = models.ForeignKey("verificacion.Token", null=True, blank=True,
                              on_delete=models.SET_NULL)
    ruta = models.CharField(max_length=255)
    metodo = models.CharField(max_length=8)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=400, blank=True)
    navegador = models.CharField(max_length=40, blank=True)
    sistema_operativo = models.CharField(max_length=40, blank=True)
    tipo_dispositivo = models.CharField(max_length=12, blank=True)
    codigo_respuesta = models.PositiveSmallIntegerField()
    creado_en = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "registro de acceso"
        verbose_name_plural = "registros de acceso"
        ordering = ["-creado_en"]


class Auditoria(models.Model):
    """Cambios realizados por usuarios (altas, bajas, ediciones, exportaciones…)."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    accion = models.CharField(max_length=30)
    entidad = models.CharField(max_length=60)
    entidad_id = models.CharField(max_length=40, blank=True)
    detalle = models.JSONField(default=dict, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "registro de auditoría"
        verbose_name_plural = "auditoría"
        ordering = ["-creado_en"]

    def __str__(self):
        return f"{self.usuario} · {self.accion} {self.entidad} {self.entidad_id}"


class AccesoImagen(models.Model):
    """Cada visualización de una imagen biométrica queda registrada (Ley 21.719)."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    imagen = models.ForeignKey("biometria.ImagenCifrada", on_delete=models.PROTECT)
    motivo = models.CharField(max_length=200)
    ip = models.GenericIPAddressField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "acceso a imagen"
        verbose_name_plural = "accesos a imágenes"


class Consentimiento(models.Model):
    """Consentimiento informado para el tratamiento de datos biométricos."""

    persona = models.ForeignKey("personas.PersonaControlada", on_delete=models.PROTECT,
                                related_name="consentimientos")
    version_texto = models.CharField(max_length=20)
    hash_texto = models.CharField(max_length=64)
    aceptado_en = models.DateTimeField(auto_now_add=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=400, blank=True)

    class Meta:
        verbose_name = "consentimiento"
        verbose_name_plural = "consentimientos"
