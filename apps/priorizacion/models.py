from django.conf import settings
from django.db import models


class Clasificacion(models.Model):
    """Resultado del motor de reglas para una instancia (flujo 3), con la regla que lo generó."""

    class Resultado(models.TextChoices):
        VERIFICADO = "VERIFICADO", "Cumplimiento verificado"
        ALERTA_GPS = "ALERTA_GPS", "Fuera de la geocerca"
        ALERTA_BIOMETRIA = "ALERTA_BIOMETRIA", "Falla biométrica"
        ALERTA_GPS_BIOMETRIA = "ALERTA_GPS_BIOMETRIA", "Fuera de la geocerca y falla biométrica"
        ALERTA_TIEMPO = "ALERTA_TIEMPO", "No verificó a tiempo"
        ALERTA_BAJA_CONFIANZA = "ALERTA_BAJA_CONFIANZA", "GPS de baja precisión"
        ALERTA_SEGURIDAD = "ALERTA_SEGURIDAD", "Alerta de seguridad"

    class Prioridad(models.TextChoices):
        ALTA = "ALTA", "Alta"
        MEDIA = "MEDIA", "Media"
        BAJA = "BAJA", "Baja"

    instancia = models.OneToOneField("verificacion.InstanciaControl", on_delete=models.PROTECT,
                                     related_name="clasificacion")
    resultado = models.CharField(max_length=22, choices=Resultado.choices)
    prioridad = models.CharField(max_length=5, choices=Prioridad.choices)
    regla_codigo = models.CharField(max_length=12)
    regla_version = models.CharField(max_length=10, default="1")
    detalle = models.JSONField(default=dict, blank=True)
    reclasificada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                          on_delete=models.PROTECT)
    # Revisión manual (S3-06): se conserva lo que decidió el motor antes de la reclasificación
    resultado_original = models.CharField(max_length=22, choices=Resultado.choices, blank=True)
    regla_original = models.CharField(max_length=12, blank=True)
    motivo_reclasificacion = models.TextField(blank=True)
    reclasificada_en = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "clasificación"
        verbose_name_plural = "clasificaciones"
        ordering = ["-creado_en"]

    def __str__(self):
        return f"{self.get_resultado_display()} ({self.regla_codigo})"


class VisitaPresencial(models.Model):
    """Evidencia del flujo 4: resultado de la fiscalización presencial de Carabineros."""

    class Resultado(models.TextChoices):
        PRESENTE = "PRESENTE", "Presente en el domicilio"
        AUSENTE = "AUSENTE", "Ausente"
        NO_UBICADO = "NO_UBICADO", "Domicilio no ubicado"
        OTRO = "OTRO", "Otro"

    persona = models.ForeignKey("personas.PersonaControlada", on_delete=models.PROTECT,
                                related_name="visitas")
    clasificacion = models.ForeignKey(Clasificacion, null=True, blank=True,
                                      on_delete=models.SET_NULL, related_name="visitas")
    funcionario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fecha_visita = models.DateTimeField()
    resultado = models.CharField(max_length=10, choices=Resultado.choices)
    observaciones = models.TextField(blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        verbose_name = "visita presencial"
        verbose_name_plural = "visitas presenciales"
        ordering = ["-fecha_visita"]
