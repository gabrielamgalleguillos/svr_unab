from datetime import timedelta

from django import forms
from django.utils import timezone

from apps.personas.models import Domicilio

from .models import Clasificacion, VisitaPresencial


class FiltroForm(forms.Form):
    """Filtros del listado, el mapa y la exportación (S3-02)."""

    fecha = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    comuna = forms.ChoiceField(required=False)
    prioridad = forms.ChoiceField(required=False, choices=[("", "Todas las prioridades")] + list(
        Clasificacion.Prioridad.choices) + [("PENDIENTE", "Pendiente")])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        comunas = (Domicilio.objects.filter(vigente=True).order_by("comuna")
                   .values_list("comuna", flat=True).distinct())
        self.fields["comuna"].choices = [("", "Todas las comunas")] + [(c, c) for c in comunas]

    def valores(self) -> dict:
        """Filtros válidos; lo inválido se ignora y se usa el día de hoy."""
        datos = self.cleaned_data if self.is_valid() else {}
        return {"fecha": datos.get("fecha") or timezone.localdate(),
                "comuna": datos.get("comuna", ""), "prioridad": datos.get("prioridad", "")}


class VisitaForm(forms.ModelForm):
    """Resultado de una visita presencial (S3-04)."""

    class Meta:
        model = VisitaPresencial
        fields = ["fecha_visita", "resultado", "observaciones"]
        labels = {"fecha_visita": "Fecha y hora de la visita"}
        widgets = {
            "fecha_visita": forms.DateTimeInput(attrs={"type": "datetime-local", "class": "campo"},
                                                format="%Y-%m-%dT%H:%M"),
            "resultado": forms.RadioSelect,
            "observaciones": forms.Textarea(attrs={"rows": 4, "class": "campo",
                                                   "maxlength": 2000}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Sin la opción vacía «---------» que Django agrega a los campos con opciones
        self.fields["resultado"].choices = VisitaPresencial.Resultado.choices

    def clean_fecha_visita(self):
        fecha = self.cleaned_data["fecha_visita"]
        if fecha > timezone.now() + timedelta(minutes=5):
            raise forms.ValidationError("La visita no puede quedar en el futuro.")
        return fecha


class RevisionForm(forms.Form):
    """Decisión sobre un caso en revisión manual (S3-06)."""

    CONFIRMAR, MANTENER = "confirmar", "mantener"
    decision = forms.ChoiceField(choices=[(CONFIRMAR, "Confirmar identidad"),
                                          (MANTENER, "Mantener la alerta")])
    motivo = forms.CharField(label="Fundamento de la decisión", max_length=500,
                             widget=forms.Textarea(attrs={"rows": 2, "class": "campo"}))

    def clean_motivo(self):
        motivo = self.cleaned_data["motivo"].strip()
        if len(motivo) < 10:
            raise forms.ValidationError("Explique la decisión (al menos 10 caracteres).")
        return motivo
