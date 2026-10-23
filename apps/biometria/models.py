from django.conf import settings
from django.db import models


class Enrolamiento(models.Model):
    """Registro inicial de identidad: foto de la cédula + selfie con prueba de vida."""

    class Estado(models.TextChoices):
        EN_CURSO = "EN_CURSO", "En curso"
        APROBADO = "APROBADO", "Aprobado"
        RECHAZADO = "RECHAZADO", "Rechazado"
        REVISION_MANUAL = "REVISION_MANUAL", "En revisión manual"

    persona = models.ForeignKey("personas.PersonaControlada", on_delete=models.PROTECT,
                                related_name="enrolamientos")
    instancia = models.ForeignKey("verificacion.InstanciaControl", null=True, blank=True,
                                  on_delete=models.PROTECT, related_name="enrolamientos")
    estado = models.CharField(max_length=16, choices=Estado.choices, default=Estado.EN_CURSO)
    intentos = models.PositiveSmallIntegerField(default=0)  # comparaciones fallidas
    procesando = models.BooleanField(default=False)          # comparación encolada
    motivo_revision = models.CharField(max_length=300, blank=True)
    iniciado_en = models.DateTimeField(auto_now_add=True)
    finalizado_en = models.DateTimeField(null=True, blank=True)
    duracion_segundos = models.PositiveIntegerField(null=True, blank=True)  # métrica OE1
    revisado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                     on_delete=models.PROTECT)
    vigente = models.BooleanField(default=True)

    class Meta:
        verbose_name = "enrolamiento"
        verbose_name_plural = "enrolamientos"

    def __str__(self):
        return f"Enrolamiento {self.persona} ({self.get_estado_display()})"


class ImagenCifrada(models.Model):
    """Imagen biométrica cifrada en disco. La BD solo guarda la ruta y el hash."""

    class Tipo(models.TextChoices):
        CEDULA = "CEDULA", "Cédula (frente)"
        CEDULA_REVERSO = "CEDULA_REVERSO", "Cédula (reverso)"
        SELFIE_ENROLAMIENTO = "SELFIE_ENROLAMIENTO", "Selfie de enrolamiento"
        SELFIE_VERIFICACION = "SELFIE_VERIFICACION", "Selfie de verificación"

    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    ruta_archivo = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    tamano_bytes = models.PositiveIntegerField()
    enrolamiento = models.ForeignKey(Enrolamiento, null=True, blank=True,
                                     on_delete=models.PROTECT, related_name="imagenes")
    intento = models.ForeignKey("verificacion.IntentoVerificacion", null=True, blank=True,
                                on_delete=models.PROTECT, related_name="imagenes")
    eliminada_en = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "imagen cifrada"
        verbose_name_plural = "imágenes cifradas"
        permissions = [("ver_imagen_biometrica", "Puede ver imágenes biométricas")]

    def __str__(self):
        return f"{self.get_tipo_display()} #{self.pk}"


class Comparacion(models.Model):
    """Evidencia del flujo 1: resultado de la comparación facial 1:1, calculado en el servidor."""

    imagen_referencia = models.ForeignKey(ImagenCifrada, on_delete=models.PROTECT,
                                          related_name="comparaciones_como_referencia")
    imagen_sonda = models.ForeignKey(ImagenCifrada, on_delete=models.PROTECT,
                                     related_name="comparaciones_como_sonda")
    modelo = models.CharField(max_length=20)
    detector = models.CharField(max_length=20)
    metrica_distancia = models.CharField(max_length=20, default="cosine")
    distancia = models.FloatField(null=True, blank=True)
    umbral = models.FloatField(null=True, blank=True)
    coincide = models.BooleanField()
    antispoofing_real = models.BooleanField(null=True, blank=True)
    antispoofing_puntaje = models.FloatField(null=True, blank=True)
    duracion_ms = models.PositiveIntegerField()
    version_deepface = models.CharField(max_length=20)
    error = models.CharField(max_length=255, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "comparación facial"
        verbose_name_plural = "comparaciones faciales"
