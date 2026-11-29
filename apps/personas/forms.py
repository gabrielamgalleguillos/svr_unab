import re

from django import forms
from django.conf import settings

from apps.core.run import normalizar_run

from .models import Domicilio, PersonaControlada

PREFIJO_CELULAR = "+569"


def normalizar_celular(valor: str) -> str | None:
    """Acepta 12345678, 912345678, 56912345678 o +56912345678 y devuelve +56912345678."""
    digitos = re.sub(r"\D", "", valor or "")
    if digitos.startswith("569") and len(digitos) == 11:
        digitos = digitos[3:]
    elif digitos.startswith("9") and len(digitos) == 9:
        digitos = digitos[1:]
    return PREFIJO_CELULAR + digitos if len(digitos) == 8 else None


class PersonaForm(forms.ModelForm):
    # Acepta el RUN con puntos (12.345.678-5); se guarda normalizado (12345678-5)
    run = forms.CharField(label="RUN", max_length=12, widget=forms.TextInput(
        attrs={"placeholder": "12.345.678-5", "data-run": "", "inputmode": "text"}))
    # El prefijo +569 es fijo en pantalla: se escriben solo los 8 dígitos
    telefono = forms.CharField(label="Teléfono celular", max_length=16, widget=forms.TextInput(
        attrs={"placeholder": "12345678", "inputmode": "numeric", "maxlength": "8",
               "class": "campo rounded-l-none"}))

    class Meta:
        model = PersonaControlada
        fields = ["run", "nombres", "apellidos", "telefono", "email",
                  "hora_inicio_control", "hora_fin_control", "canal_preferido",
                  "fecha_inicio_pena", "fecha_fin_pena"]
        labels = {
            "email": "Correo electrónico (opcional)",
            "canal_preferido": "Canal de aviso preferido",
            "fecha_inicio_pena": "Inicio de la pena",
            "fecha_fin_pena": "Término de la pena",
        }
        widgets = {
            "nombres": forms.TextInput(attrs={"class": "campo uppercase"}),
            "apellidos": forms.TextInput(attrs={"class": "campo uppercase"}),
            "hora_inicio_control": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "hora_fin_control": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "fecha_inicio_pena": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_fin_pena": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nombre, campo in self.fields.items():
            campo.widget.attrs.setdefault("class", "campo")
            campo.required = nombre != "email"  # todos obligatorios, salvo el correo
        if not self.instance.pk:  # horario de la reclusión parcial nocturna (Ley 18.216)
            self.initial.setdefault("hora_inicio_control", "22:00")
            self.initial.setdefault("hora_fin_control", "06:00")
        if self.instance.pk:  # el RUN identifica a la persona: no se edita
            self.fields["run"].disabled = True
            self.initial["telefono"] = (self.instance.telefono or "").removeprefix(PREFIJO_CELULAR)

    def clean_run(self):
        try:
            run = normalizar_run(self.cleaned_data["run"])
        except ValueError:
            raise forms.ValidationError("El RUN no es válido (revise el dígito verificador).")
        repetido = PersonaControlada.objects.filter(run=run).exclude(pk=self.instance.pk)
        if repetido.exists():
            raise forms.ValidationError("Ya existe una persona registrada con este RUN.")
        return run

    def clean_telefono(self):
        telefono = normalizar_celular(self.cleaned_data["telefono"])
        if telefono is None:
            raise forms.ValidationError("Ingrese los 8 dígitos del celular (después de +569).")
        return telefono

    def clean(self):
        datos = super().clean()
        inicio, fin = datos.get("fecha_inicio_pena"), datos.get("fecha_fin_pena")
        if inicio and fin and fin < inicio:
            self.add_error("fecha_fin_pena", "La fecha de término no puede ser anterior al inicio.")
        if datos.get("hora_inicio_control") == datos.get("hora_fin_control") is not None:
            self.add_error("hora_fin_control", "El horario de control no puede durar cero minutos.")
        return datos


class DomicilioForm(forms.Form):
    direccion_texto = forms.CharField(
        label="Dirección", max_length=255,
        widget=forms.TextInput(attrs={"placeholder": "Escriba calle y número para ver sugerencias",
                                      "autocomplete": "off", "class": "campo uppercase"}))
    comuna = forms.CharField(max_length=60, widget=forms.TextInput(attrs={"class": "campo uppercase"}))
    region = forms.CharField(label="Región", max_length=60,
                             widget=forms.TextInput(attrs={"class": "campo uppercase"}))
    radio_metros = forms.IntegerField(
        label="Radio de la geocerca (m)", initial=settings.GEOCERCA_RADIO_DEFECTO,
        min_value=settings.GEOCERCA_RADIO_MIN, max_value=settings.GEOCERCA_RADIO_MAX,
        widget=forms.NumberInput(attrs={"step": 5}))
    # Los completa el mapa o la sugerencia elegida (static/js/mapa_domicilio.js)
    latitud = forms.DecimalField(max_digits=9, decimal_places=6, required=False,
                                 widget=forms.HiddenInput)
    longitud = forms.DecimalField(max_digits=9, decimal_places=6, required=False,
                                  widget=forms.HiddenInput)
    fuente_geocodificacion = forms.ChoiceField(choices=Domicilio.Fuente.choices, required=False,
                                               widget=forms.HiddenInput)
    precision_geocodificacion = forms.ChoiceField(choices=Domicilio.Precision.choices,
                                                  required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs.setdefault("class", "campo")

    def clean(self):
        datos = super().clean()
        if (datos.get("latitud") is None) != (datos.get("longitud") is None):
            raise forms.ValidationError("La ubicación en el mapa está incompleta.")
        for campo in ("fuente_geocodificacion", "precision_geocodificacion"):
            if not datos.get(campo):
                datos.pop(campo, None)
        return datos

    @classmethod
    def desde_domicilio(cls, domicilio: Domicilio | None):
        if domicilio is None:
            return cls()
        return cls(initial={
            "direccion_texto": domicilio.direccion_texto, "comuna": domicilio.comuna,
            "region": domicilio.region, "radio_metros": domicilio.radio_metros,
            "latitud": domicilio.latitud, "longitud": domicilio.longitud,
            "fuente_geocodificacion": domicilio.fuente_geocodificacion,
            "precision_geocodificacion": domicilio.precision_geocodificacion,
        })


class BajaForm(forms.Form):
    motivo = forms.CharField(max_length=300, widget=forms.Textarea(attrs={"rows": 3, "class": "campo"}))
