"""Administración de cuentas de funcionarios de Carabineros, con el estilo del sitio.

La responsable del sistema (superusuario) y el administrador de casos crean cuentas, cambian roles y
fijan contraseñas de los dos roles; nadie puede editar una cuenta de superusuario desde aquí.
Cada cambio queda auditado.
"""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from . import auditoria, roles
from .forms import ClaveForm, UsuarioForm
from .models import Usuario


def solo_superusuario(vista):
    @wraps(vista)
    @login_required
    def envoltura(request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied
        return vista(request, *args, **kwargs)
    return envoltura


# Superusuario o administrador de casos (roles.tiene_rol deja pasar al superusuario)
administra_usuarios = roles.rol_requerido(roles.ADMIN_CASOS)


@administra_usuarios
def lista(request):
    q = request.GET.get("q", "").strip()
    usuarios = Usuario.objects.prefetch_related("groups").order_by("-is_active", "nombre_completo")
    if not request.user.is_superuser:
        usuarios = usuarios.filter(is_superuser=False)  # el administrador de casos no ve al supervisor
    if q:
        usuarios = usuarios.filter(Q(nombre_completo__icontains=q) | Q(email__icontains=q)
                                   | Q(codigo_funcionario__icontains=q))
    pagina = Paginator(usuarios, 25).get_page(request.GET.get("pagina"))
    for u in pagina:
        u.rol = roles.nombre_rol(u)
    return render(request, "core/usuarios.html", {"pagina": pagina, "q": q})


@administra_usuarios
def nuevo(request):
    form = UsuarioForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        usuario = form.save()
        auditoria.registrar(request.user, "crear_usuario", usuario,
                            {"rol": form.cleaned_data["rol"]}, request)
        messages.success(request, f"Cuenta creada para {usuario.nombre_completo}.")
        return redirect("core:usuarios")
    return render(request, "core/usuario_form.html", {"form": form, "titulo": "Nuevo usuario"})


@administra_usuarios
def editar(request, pk):
    usuario = get_object_or_404(Usuario, pk=pk, is_superuser=False)
    form = UsuarioForm(request.POST or None, instance=usuario)
    if request.method == "POST" and form.is_valid():
        antes = roles.nombre_rol(usuario)
        usuario = form.save()
        auditoria.registrar(request.user, "editar_usuario", usuario,
                            {"rol_anterior": antes, "rol": form.cleaned_data["rol"],
                             "activo": usuario.is_active}, request)
        messages.success(request, "Cambios guardados.")
        return redirect("core:usuarios")
    return render(request, "core/usuario_form.html",
                  {"form": form, "titulo": "Editar usuario", "usuario_editado": usuario})


@administra_usuarios
def clave(request, pk):
    usuario = get_object_or_404(Usuario, pk=pk, is_superuser=False)
    form = ClaveForm(usuario, request.POST or None)
    if request.method == "POST" and form.is_valid():
        usuario.set_password(form.cleaned_data["clave"])
        usuario.save(update_fields=["password"])
        auditoria.registrar(request.user, "cambiar_clave_usuario", usuario, request=request)
        messages.success(request, f"Contraseña actualizada para {usuario.nombre_completo}.")
        return redirect("core:usuarios")
    return render(request, "core/usuario_clave.html", {"form": form, "usuario_editado": usuario})
