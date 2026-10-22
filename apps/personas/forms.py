import re

from django import forms
from django.conf import settings

from apps.core.rut import normalizar_rut

from .models import Domicilio, PersonaControlada

TELEFONO_CHILE = re.compile(r"^\+569\d{8}$")


class PersonaForm(forms.ModelForm):
    # Acepta el RUT con puntos (12.345.678-5); se guarda normalizado (12345678-5)
    rut = forms.CharField(label="RUT", max_length=12,
                          widget=forms.TextInput(attrs={"placeholder": "12.345.678-5"}))

    class Meta:
        model = PersonaControlada
        fields = ["rut", "nombres", "apellidos", "telefono", "email", "tipo_pena",
                  "hora_inicio_control", "hora_fin_control", "canal_preferido",
                  "fecha_inicio_pena", "fecha_fin_pena"]
        labels = {
            "tipo_pena": "Tipo de pena",
            "canal_preferido": "Canal de aviso preferido",
            "fecha_inicio_pena": "Inicio de la pena",
            "fecha_fin_pena": "Término de la pena",
        }
        widgets = {
            "telefono": forms.TextInput(attrs={"placeholder": "+56912345678"}),
            "hora_inicio_control": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "hora_fin_control": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "fecha_inicio_pena": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_fin_pena": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs.setdefault("class", "campo")
        if self.instance.pk:  # el RUT identifica a la persona: no se edita
            self.fields["rut"].disabled = True

    def clean_rut(self):
        try:
            rut = normalizar_rut(self.cleaned_data["rut"])
        except ValueError:
            raise forms.ValidationError("El RUT no es válido (revise el dígito verificador).")
        repetido = PersonaControlada.objects.filter(rut=rut).exclude(pk=self.instance.pk)
        if repetido.exists():
            raise forms.ValidationError("Ya existe una persona registrada con este RUT.")
        return rut

    def clean_telefono(self):
        telefono = re.sub(r"[\s\-]", "", self.cleaned_data["telefono"])
        if not TELEFONO_CHILE.match(telefono):
            raise forms.ValidationError("Ingrese un celular chileno con formato +569XXXXXXXX.")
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
    direccion_texto = forms.CharField(label="Dirección", max_length=255,
                                      widget=forms.TextInput(attrs={"placeholder": "Av. Ejemplo 1234, depto 56"}))
    comuna = forms.CharField(max_length=60)
    region = forms.CharField(label="Región", max_length=60, required=False)
    radio_metros = forms.IntegerField(
        label="Radio de la geocerca (m)", initial=settings.GEOCERCA_RADIO_DEFECTO,
        min_value=settings.GEOCERCA_RADIO_MIN, max_value=settings.GEOCERCA_RADIO_MAX,
        widget=forms.NumberInput(attrs={"step": 5}))
    # Los completa el mapa (static/js/mapa_domicilio.js)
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
