from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.run import formatear_run, normalizar_run, validador_run


class PersonaControlada(models.Model):
    """Persona en reclusión parcial nocturna controlada por Carabineros. No tiene cuenta.

    La remisión condicional queda fuera del alcance: la controla Gendarmería mediante la
    presentación mensual del condenado (decisión del 24-11-2026, informe sección 2.4)."""

    class TipoPena(models.TextChoices):
        RECLUSION_NOCTURNA = "RECLUSION_NOCTURNA", "Reclusión parcial nocturna"

    class Canal(models.TextChoices):
        WHATSAPP = "WHATSAPP", "WhatsApp"
        SMS = "SMS", "SMS"
        CORREO = "CORREO", "Correo electrónico"

    class Estado(models.TextChoices):
        PENDIENTE_ENROLAMIENTO = "PENDIENTE_ENROLAMIENTO", "Pendiente de enrolamiento"
        ACTIVA = "ACTIVA", "Activa"
        REVISION_MANUAL = "REVISION_MANUAL", "En revisión manual"
        BAJA = "BAJA", "Dada de baja"

    run = models.CharField("RUN", max_length=10, unique=True, validators=[validador_run])
    nombres = models.CharField(max_length=100)
    apellidos = models.CharField(max_length=100)
    telefono = models.CharField("teléfono", max_length=15, help_text="Formato +569XXXXXXXX")
    email = models.EmailField("correo electrónico", blank=True)
    tipo_pena = models.CharField(max_length=20, choices=TipoPena.choices,
                                 default=TipoPena.RECLUSION_NOCTURNA, editable=False)
    hora_inicio_control = models.TimeField("inicio del horario de control")
    hora_fin_control = models.TimeField("fin del horario de control")
    canal_preferido = models.CharField(max_length=8, choices=Canal.choices, default=Canal.WHATSAPP)
    estado = models.CharField(max_length=24, choices=Estado.choices,
                              default=Estado.PENDIENTE_ENROLAMIENTO)
    fecha_inicio_pena = models.DateField()
    fecha_fin_pena = models.DateField()
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="personas_creadas")
    actualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                        related_name="personas_actualizadas", null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "persona controlada"
        verbose_name_plural = "personas controladas"
        ordering = ["apellidos", "nombres"]

    def __str__(self):
        return f"{self.nombre_completo} ({self.run_formateado})"

    def save(self, *args, **kwargs):
        self.run = normalizar_run(self.run)
        # Los registros se guardan en mayúsculas; el correo, en minúsculas
        self.nombres = self.nombres.strip().upper()
        self.apellidos = self.apellidos.strip().upper()
        self.email = (self.email or "").strip().lower()
        super().save(*args, **kwargs)

    @property
    def nombre_completo(self):
        return f"{self.nombres} {self.apellidos}"

    @property
    def run_formateado(self):
        return formatear_run(self.run)

    @property
    def domicilio_vigente(self):
        return self.domicilios.filter(vigente=True).first()


class Domicilio(models.Model):
    """Domicilio y geocerca. Se conserva el historial; solo uno está vigente."""

    class Fuente(models.TextChoices):
        NOMINATIM = "NOMINATIM", "Nominatim (OpenStreetMap)"
        PHOTON = "PHOTON", "Sugerencia de dirección (OpenStreetMap)"
        MANUAL = "MANUAL", "Ajuste manual en el mapa"

    class Precision(models.TextChoices):
        ALTA = "ALTA", "Número de casa"
        MEDIA = "MEDIA", "Calle"
        BAJA = "BAJA", "Barrio o comuna"

    persona = models.ForeignKey(PersonaControlada, on_delete=models.CASCADE,
                                related_name="domicilios")
    direccion_texto = models.CharField("dirección", max_length=255)
    comuna = models.CharField(max_length=60)
    region = models.CharField("región", max_length=60, blank=True)
    latitud = models.DecimalField(max_digits=9, decimal_places=6)
    longitud = models.DecimalField(max_digits=9, decimal_places=6)
    radio_metros = models.PositiveSmallIntegerField(
        "radio de la geocerca (m)",
        default=settings.GEOCERCA_RADIO_DEFECTO,
        validators=[MinValueValidator(settings.GEOCERCA_RADIO_MIN),
                    MaxValueValidator(settings.GEOCERCA_RADIO_MAX)],
    )
    fuente_geocodificacion = models.CharField(max_length=10, choices=Fuente.choices)
    precision_geocodificacion = models.CharField(max_length=5, choices=Precision.choices)
    respuesta_nominatim = models.JSONField(null=True, blank=True)
    vigente = models.BooleanField(default=True)
    geocodificado_en = models.DateTimeField(auto_now_add=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        verbose_name = "domicilio"
        verbose_name_plural = "domicilios"

    def __str__(self):
        return f"{self.direccion_texto}, {self.comuna}"

    def save(self, *args, **kwargs):
        self.direccion_texto = self.direccion_texto.strip().upper()
        self.comuna = self.comuna.strip().upper()
        self.region = (self.region or "").strip().upper()
        super().save(*args, **kwargs)


class LoteImportacion(models.Model):
    """Carga masiva de personas desde una planilla Excel (se procesa en segundo plano)."""

    class Estado(models.TextChoices):
        EN_COLA = "EN_COLA", "En cola"
        PROCESANDO = "PROCESANDO", "Procesando"
        TERMINADO = "TERMINADO", "Terminado"
        ERROR = "ERROR", "Error"

    archivo_nombre = models.CharField(max_length=255)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.EN_COLA)
    total_filas = models.PositiveIntegerField(default=0)
    aceptadas = models.PositiveIntegerField(default=0)
    rechazadas = models.PositiveIntegerField(default=0)
    errores = models.JSONField(default=list, blank=True)
    # Filas ya validadas que esperan geocodificación; se vacía al terminar (minimización de datos)
    filas_pendientes = models.JSONField(default=list, blank=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado_en = models.DateTimeField(auto_now_add=True)
    terminado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "lote de importación"
        verbose_name_plural = "lotes de importación"
        ordering = ["-creado_en"]

    @property
    def procesadas(self):
        return self.aceptadas + self.rechazadas

    @property
    def porcentaje(self):
        return round(100 * self.procesadas / self.total_filas) if self.total_filas else 100


class MovimientoPersona(models.Model):
    """Evidencia del flujo 5: quién dio de alta, editó o dio de baja a una persona, y cuándo."""

    class Tipo(models.TextChoices):
        ALTA_MANUAL = "ALTA_MANUAL", "Alta manual"
        ALTA_CSV = "ALTA_CSV", "Alta por importación Excel"
        EDICION = "EDICION", "Edición"
        BAJA = "BAJA", "Baja"

    persona = models.ForeignKey(PersonaControlada, on_delete=models.PROTECT,
                                related_name="movimientos")
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    detalle = models.JSONField(default=dict, blank=True)
    lote_importacion = models.ForeignKey(LoteImportacion, null=True, blank=True,
                                         on_delete=models.SET_NULL)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "movimiento de persona"
        verbose_name_plural = "movimientos de personas"
        ordering = ["-creado_en"]
