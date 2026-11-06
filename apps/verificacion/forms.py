from django import forms

from apps.core.run import normalizar_run, validar_run
from apps.personas.models import Domicilio, PersonaControlada


class LanzarForm(forms.Form):
    """Lanzar un control a todas las personas, a una muestra aleatoria o a una persona (S2-08)."""

    TODAS, MUESTRA, UNA = "todas", "muestra", "una"

    alcance = forms.ChoiceField(choices=[(TODAS, "Todas"), (MUESTRA, "Muestra aleatoria"),
                                         (UNA, "Una persona")], initial=MUESTRA,
                                widget=forms.RadioSelect)
    tamano = forms.IntegerField(label="Tamaño de la muestra", min_value=1, required=False,
                                initial=5)
    comuna = forms.ChoiceField(label="Comuna", required=False)
    run = forms.CharField(label="RUN", required=False, max_length=12)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        comunas = (Domicilio.objects.filter(vigente=True).order_by("comuna")
                   .values_list("comuna", flat=True).distinct())
        self.fields["comuna"].choices = [("", "Todas")] + [(c, c) for c in comunas]
        self.persona = None

    def clean(self):
        datos = super().clean()
        alcance = datos.get("alcance")
        if alcance == self.MUESTRA and not datos.get("tamano"):
            self.add_error("tamano", "Indique el tamaño de la muestra.")
        if alcance == self.UNA:
            run = datos.get("run", "")
            if not validar_run(run):
                self.add_error("run", "Ingrese un RUN válido.")
            else:
                self.persona = PersonaControlada.objects.filter(run=normalizar_run(run)).first()
                if self.persona is None:
                    self.add_error("run", "No hay ninguna persona registrada con ese RUN.")
        return datos
