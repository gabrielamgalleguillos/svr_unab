from django.db import models


class EnvioNotificacion(models.Model):
    """Bitácora de envíos (flujo 2): cada intento por cada canal es una fila."""

    class Canal(models.TextChoices):
        WHATSAPP = "WHATSAPP", "WhatsApp"
        SMS = "SMS", "SMS"
        CORREO = "CORREO", "Correo electrónico"

    class Estado(models.TextChoices):
        EN_COLA = "EN_COLA", "En cola"
        ENVIADO = "ENVIADO", "Enviado"
        ENTREGADO = "ENTREGADO", "Entregado"
        LEIDO = "LEIDO", "Leído"
        FALLIDO = "FALLIDO", "Fallido"

    instancia = models.ForeignKey("verificacion.InstanciaControl", on_delete=models.PROTECT,
                                  related_name="envios")
    token = models.ForeignKey("verificacion.Token", on_delete=models.PROTECT,
                              related_name="envios")
    canal = models.CharField(max_length=8, choices=Canal.choices)
    destino_enmascarado = models.CharField(max_length=60)
    numero_intento = models.PositiveSmallIntegerField(default=1)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.EN_COLA)
    id_externo = models.CharField(max_length=120, blank=True)
    error = models.CharField(max_length=255, blank=True)
    enviado_en = models.DateTimeField(null=True, blank=True)
    entregado_en = models.DateTimeField(null=True, blank=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "envío de notificación"
        verbose_name_plural = "envíos de notificaciones"
        ordering = ["-actualizado_en"]
