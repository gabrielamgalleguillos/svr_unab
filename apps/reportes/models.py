from django.db import models


class ChequeoDisponibilidad(models.Model):
    """Monitor de disponibilidad del piloto (OE4)."""

    url = models.CharField(max_length=255)
    codigo_http = models.PositiveSmallIntegerField(null=True, blank=True)
    latencia_ms = models.PositiveIntegerField(null=True, blank=True)
    ok = models.BooleanField()
    error = models.CharField(max_length=120, blank=True)  # p. ej. «Timeout» si no respondió
    creado_en = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "chequeo de disponibilidad"
        verbose_name_plural = "chequeos de disponibilidad"
        ordering = ["-creado_en"]
