from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import Group
from django.db import transaction

from . import roles
from .models import Usuario


class LoginForm(AuthenticationForm):
    username = forms.EmailField(
        label="Correo electrónico",
        widget=forms.EmailInput(attrs={"autofocus": True, "placeholder": "funcionario@ejemplo.cl"}),
    )
    password = forms.CharField(
        label="Contraseña",
        strip=False,
        widget=forms.PasswordInput(attrs={"placeholder": "••••••••", "id": "pwd"}),
    )

    error_messages = {
        "invalid_login": "Correo o contraseña incorrectos.",
        "inactive": "Esta cuenta está desactivada.",
    }


class UsuarioForm(forms.ModelForm):
    """Alta y edición de cuentas de funcionarios de Carabineros (solo superusuario)."""

    ROLES = [(roles.ADMIN_CASOS, roles.ADMIN_CASOS), (roles.CARABINEROS, roles.CARABINEROS)]

    rol = forms.ChoiceField(label="Rol", choices=ROLES, widget=forms.RadioSelect)
    clave = forms.CharField(label="Contraseña inicial", strip=False, required=False,
                            widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    clave2 = forms.CharField(label="Repita la contraseña", strip=False, required=False,
                             widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    class Meta:
        model = Usuario
        fields = ["nombre_completo", "email", "codigo_funcionario", "is_active"]
        labels = {"nombre_completo": "Nombre completo", "email": "Correo electrónico (para ingresar)",
                  "codigo_funcionario": "Código de funcionario (opcional)",
                  "is_active": "Cuenta activa"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.nuevo = not self.instance.pk
        for nombre, campo in self.fields.items():
            if nombre not in ("rol", "is_active"):
                campo.widget.attrs.setdefault("class", "campo")
        self.fields["nombre_completo"].required = True
        if self.nuevo:
            self.fields["clave"].required = self.fields["clave2"].required = True
            del self.fields["is_active"]
        else:
            del self.fields["clave"], self.fields["clave2"]
            grupo = self.instance.groups.filter(name__in=roles.PERMISOS.keys()).first()
            self.initial["rol"] = grupo.name if grupo else None

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean(self):
        datos = super().clean()
        if self.nuevo and datos.get("clave"):
            if datos["clave"] != datos.get("clave2"):
                self.add_error("clave2", "Las contraseñas no coinciden.")
            else:
                usuario = Usuario(email=datos.get("email", ""),
                                  nombre_completo=datos.get("nombre_completo", ""))
                try:
                    password_validation.validate_password(datos["clave"], usuario)
                except forms.ValidationError as e:
                    self.add_error("clave", e)
        return datos

    @transaction.atomic
    def save(self, commit=True):
        usuario = super().save(commit=False)
        usuario.username = usuario.email  # el ingreso es por correo; username debe ser único
        if self.nuevo:
            usuario.set_password(self.cleaned_data["clave"])
        usuario.save()
        usuario.groups.remove(*Group.objects.filter(name__in=roles.PERMISOS.keys()))
        usuario.groups.add(Group.objects.get(name=self.cleaned_data["rol"]))
        return usuario


class ClaveForm(forms.Form):
    """El superusuario fija una contraseña nueva a otra cuenta."""

    clave = forms.CharField(label="Contraseña nueva", strip=False,
                            widget=forms.PasswordInput(attrs={"class": "campo", "autocomplete": "new-password"}))
    clave2 = forms.CharField(label="Repita la contraseña", strip=False,
                             widget=forms.PasswordInput(attrs={"class": "campo", "autocomplete": "new-password"}))

    def __init__(self, usuario, *args, **kwargs):
        self.usuario = usuario
        super().__init__(*args, **kwargs)

    def clean(self):
        datos = super().clean()
        if datos.get("clave") and datos["clave"] != datos.get("clave2"):
            self.add_error("clave2", "Las contraseñas no coinciden.")
        elif datos.get("clave"):
            try:
                password_validation.validate_password(datos["clave"], self.usuario)
            except forms.ValidationError as e:
                self.add_error("clave", e)
        return datos
