"""
El ingreso con cuenta de red en /admin/: vínculos (solo lectura) y usuarios.

Con el directorio habilitado, «Agregar usuario» crea una CUENTA DEL DIRECTORIO: pide solo el nombre de
la cuenta de red, consulta al AD con la cuenta de servicio (no usa ni pide la clave del funcionario y
no suma intentos al bloqueo) y guarda el usuario sin contraseña local y con su vínculo. Antes, el
formulario de Django creaba una cuenta LOCAL con clave, con la que el directorio nunca entra
(ver cuentas.py): el funcionario no podía ingresar con su cuenta de red.

Las cuentas locales (superusuarios de emergencia) se crean con `manage.py createsuperuser`. Con el
directorio apagado, el alta es la de Django de siempre.

El admin de usuarios de Django se reemplaza solo al cargar este módulo, si es el de serie
(django.contrib.auth.admin.UserAdmin). Una app con su propio UserAdmin agrega
CuentasDelDirectorioAdminMixin a su clase; si no lo hace, el chequeo ingreso_directorio.W001 lo avisa
(ver apps.py).
"""

import logging

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.exceptions import NotRegistered
from django.contrib.admin.options import IS_POPUP_VAR, ActionLocation
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError

from ingreso_directorio.dominio import (
    ConfiguracionInvalida,
    DirectorioNoDisponible,
    FormaUsuario,
    UsuarioIngresado,
)

from . import backend
from .ajustes import config_actual, habilitado
from .cuentas import NoSeVincula, adoptar_si_ya_ingreso, pasar_al_directorio, vincular_nuevo
from .models import VinculoDirectorio

logger = logging.getLogger("ingreso_directorio")

AVISO_NO_ENCONTRADA = (
    "{usuario} quedó creado, pero el directorio no lo encuentra entre las cuentas habilitadas del grupo "
    "de acceso: no podrá ingresar hasta que Operaciones lo agregue al grupo (o hasta corregir el nombre "
    "si no es el de su cuenta de red)."
)
AVISO_SIN_DIRECTORIO = (
    "{usuario} quedó creado, pero no se pudo consultar al directorio para confirmar su cuenta de red. "
    "Se confirmará en su primer ingreso."
)


@admin.register(VinculoDirectorio)
class VinculoDirectorioAdmin(admin.ModelAdmin):
    """
    Quién ingresa con su cuenta de red. Solo lectura: los vínculos los crean el alta de usuarios del
    admin, el primer ingreso y `manage.py vincular_cuenta_directorio`. Borrar uno desvincula al
    usuario: deja de poder entrar por el directorio (y como no tiene clave local, por ningún lado hasta
    que se le asigne una).
    """

    list_display = ("user", "guid", "creado")
    search_fields = ("user__username", "user__email", "guid")
    list_select_related = ("user",)
    readonly_fields = ("user", "guid", "creado")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class FormularioCuentaDelDirectorio(forms.ModelForm):
    """Alta de un funcionario por su cuenta de red: solo el nombre; nada de contraseñas."""

    username = forms.CharField(
        label="Cuenta de red",
        max_length=150,
        help_text=(
            "El usuario con que entra a Windows, por ejemplo nombre.apellido (también sirve MAIPU\\nombre.apellido)."
        ),
    )

    class Meta:
        model = get_user_model()
        fields = ("username",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cuenta = None  # CuentaDirectorio si el directorio la encontró
        self.aviso = None  # AVISO_* para mostrar después de guardar

    def clean_username(self):
        usuario = UsuarioIngresado.desde_texto(self.cleaned_data["username"])
        if usuario is None:
            raise forms.ValidationError("Escriba el nombre de la cuenta de red, por ejemplo nombre.apellido.")
        self.cuenta, self.aviso = self._buscar(usuario)
        if self.cuenta is None and usuario.forma is FormaUsuario.UPN and self.aviso is AVISO_SIN_DIRECTORIO:
            raise forms.ValidationError(
                "No se pudo consultar al directorio para traducir el correo. Escriba el nombre de la cuenta de red "
                "(sin @)."
            )
        if self.cuenta is None and usuario.forma is FormaUsuario.UPN:
            raise forms.ValidationError(
                "El directorio no encontró ese correo. Escriba el nombre de la cuenta de red (sin @): lo que "
                "va antes de la @ no siempre es el nombre de la cuenta."
            )
        nombre = self.cuenta.usuario if self.cuenta is not None else usuario.valor
        if get_user_model().objects.filter(username__iexact=nombre).exists():
            raise forms.ValidationError(f"Ya existe un usuario {nombre}.")
        if self.cuenta is not None and VinculoDirectorio.objects.filter(guid=self.cuenta.guid).exists():
            raise forms.ValidationError(
                f"La cuenta de red {nombre} ya está vinculada a otro usuario (ver Vínculos con el directorio)."
            )
        return nombre

    @staticmethod
    def _buscar(usuario):
        """(cuenta o None, aviso o None). Usa la cuenta de servicio: no suma intentos al bloqueo."""
        try:
            cuenta = backend.construir_directorio(config_actual()).buscar(usuario)
        except (DirectorioNoDisponible, ConfiguracionInvalida) as error:
            logger.warning("Alta en el admin: no se pudo consultar al directorio: %s", error)
            return None, AVISO_SIN_DIRECTORIO
        return cuenta, (None if cuenta is not None else AVISO_NO_ENCONTRADA)


class CuentasDelDirectorioAdminMixin:
    """
    Para el ModelAdmin del usuario (antes de UserAdmin en las bases). Con el directorio habilitado:
    el alta crea cuentas del directorio, la lista muestra cómo ingresa cada uno y hay una acción para
    pasar cuentas locales al directorio (solo para quien puede modificar usuarios). Con el directorio
    apagado no cambia nada. La acción se ofrece aunque la clase defina su propio `actions`.
    """

    add_form_directorio = FormularioCuentaDelDirectorio
    actions = ["pasar_al_directorio"]

    def _es_alta_del_directorio(self, obj):
        return obj is None and habilitado()

    def get_form(self, request, obj=None, **kwargs):
        if self._es_alta_del_directorio(obj):
            kwargs["form"] = self.add_form_directorio
        return super().get_form(request, obj, **kwargs)

    def get_fieldsets(self, request, obj=None):
        if self._es_alta_del_directorio(obj):
            return ((None, {"fields": ("username",)}),)
        return super().get_fieldsets(request, obj)

    def save_model(self, request, obj, form, change):
        if change or not isinstance(form, FormularioCuentaDelDirectorio):
            return super().save_model(request, obj, form, change)
        try:
            vincular_nuevo(obj, form.cuenta)
        except IntegrityError:
            # Entre validar y guardar, la persona ingresó por primera vez (o la dio de alta otra
            # sesión) y su usuario ya existe vinculado: el alta lo adopta en vez de fallar con un 500.
            if not adoptar_si_ya_ingreso(obj, form.cuenta):
                raise
            obj._adoptado_por_el_alta = True  # para no registrar como «añadido» a un usuario que ya existía
            self.message_user(request, f"{obj.username} ya existía como cuenta del directorio.", messages.INFO)
            return None
        if form.cuenta is not None:
            # Para comprobar a simple vista que es la persona correcta (un error de tipeo puede dar
            # con otra cuenta del grupo).
            datos = " ".join(filter(None, (obj.first_name, obj.last_name)))
            self.message_user(
                request, f"El directorio confirmó la cuenta {obj.username}: {datos} <{obj.email}>.", messages.INFO
            )
        if form.aviso:
            self.message_user(request, form.aviso.format(usuario=obj.username), messages.WARNING)
        return None

    def log_addition(self, request, obj, message):
        if getattr(obj, "_adoptado_por_el_alta", False):
            return None
        return super().log_addition(request, obj, message)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("vinculo_directorio")

    def get_list_display(self, request):
        columnas = super().get_list_display(request)
        return (*columnas, "ingreso") if habilitado() else columnas

    @admin.display(description="Ingresa con")
    def ingreso(self, obj):
        return "Cuenta de red" if hasattr(obj, "vinculo_directorio") else "Clave local"

    def get_actions(self, request, action_location=ActionLocation.CHANGE_LIST):
        acciones = super().get_actions(request, action_location)
        if not habilitado() or not self.has_change_permission(request):
            acciones.pop("pasar_al_directorio", None)
        elif (
            action_location == ActionLocation.CHANGE_LIST
            and "pasar_al_directorio" not in acciones
            # Como Django: sin acciones en los popups de selección ni si la clase las apagó (actions = None).
            and self.actions is not None
            and IS_POPUP_VAR not in request.GET
        ):
            acciones["pasar_al_directorio"] = self.get_action("pasar_al_directorio")
        return acciones

    @admin.action(permissions=["change"], description="Pasar al ingreso con cuenta de red (quita la clave local)")
    def pasar_al_directorio(self, request, queryset):
        if not self.has_change_permission(request):  # además de permissions=: quita claves a otros
            raise PermissionDenied
        pasados = []
        for usuario in queryset:
            try:
                if pasar_al_directorio(usuario):
                    pasados.append(usuario.username)
            except NoSeVincula as error:
                self.message_user(request, str(error), messages.ERROR)
        if pasados:
            self.message_user(
                request, f"Ingresan solo con su cuenta de red: {', '.join(sorted(pasados))}.", messages.SUCCESS
            )


class UsuarioAdmin(CuentasDelDirectorioAdminMixin, UserAdmin):
    """El UserAdmin de Django con las cuentas del directorio."""


def usa_cuentas_del_directorio(sitio=None):
    """True si el admin de usuarios del sitio (por defecto, admin.site) ya crea cuentas del directorio."""
    sitio = sitio or admin.site
    try:
        return isinstance(sitio.get_model_admin(get_user_model()), CuentasDelDirectorioAdminMixin)
    except NotRegistered:
        return True  # sin admin de usuarios, no hay alta que corregir


def _reemplazar_useradmin_de_serie(sitio):
    modelo = get_user_model()
    try:
        actual = sitio.get_model_admin(modelo)
    except NotRegistered:
        return
    if type(actual) is UserAdmin:
        sitio.unregister(modelo)
        sitio.register(modelo, UsuarioAdmin)


_reemplazar_useradmin_de_serie(admin.site)
