"""Chequeos de Django (`manage.py check`, y al arrancar) de la integración con el admin."""

from django.core import checks

from .ajustes import habilitado


def admin_de_usuarios(app_configs, **kwargs):
    """
    ingreso_directorio.W001: con el directorio habilitado, el admin de usuarios crea cuentas LOCALES
    (con clave), con las que el directorio nunca entra. Pasa cuando la app tiene su propio UserAdmin
    y no le agregó CuentasDelDirectorioAdminMixin (el de serie se reemplaza solo, ver admin.py).
    """
    from django.apps import apps  # noqa: PLC0415

    if not habilitado() or not apps.is_installed("django.contrib.admin"):
        return []
    from .admin import usa_cuentas_del_directorio  # noqa: PLC0415

    if usa_cuentas_del_directorio():
        return []
    return [
        checks.Warning(
            "El admin de usuarios crea cuentas locales: los funcionarios que se agreguen ahí no podrán "
            "ingresar con su cuenta de red.",
            hint="Agregar ingreso_directorio.django.admin.CuentasDelDirectorioAdminMixin a la clase del "
            "UserAdmin de la app (antes de UserAdmin).",
            id="ingreso_directorio.W001",
        )
    ]
