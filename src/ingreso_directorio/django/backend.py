"""
Backends de autenticación de Django para el directorio, y raíz de composición: el único lugar que
elige las implementaciones concretas de los puertos (adaptador LDAP, caché de Django, usuarios de
Django) y arma el caso de uso. Traduce sus resultados al contrato de Django:

    usuario de Django  -> ingreso aceptado
    None               -> "no lo reconozco": Django prueba el backend siguiente (CuentaLocalBackend,
                          si las cuentas locales están habilitadas)
    PermissionDenied   -> rechazo definitivo: Django NO prueba los demás backends

Se activan con DIRECTORIO_HABILITADO=true (ver ajustes.backends_de_autenticacion).
"""

import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.core.cache import caches
from django.core.exceptions import PermissionDenied

from ingreso_directorio.adaptadores.ldap import DirectorioLdap
from ingreso_directorio.dominio import ConfiguracionInvalida, DirectorioNoDisponible, IngresoBloqueado
from ingreso_directorio.ingreso import IngresoPorDirectorio
from ingreso_directorio.limitador import LimitadorDeFallos

from .ajustes import config_actual
from .cuentas import CuentasDjango

logger = logging.getLogger("ingreso_directorio")


def construir_directorio(config):
    """El adaptador del directorio. Agregar otro tipo de directorio es cambiar solo esta función."""
    return DirectorioLdap(config)


def construir_ingreso():
    """El caso de uso con sus dependencias reales, desde settings.INGRESO_DIRECTORIO."""
    config = config_actual()
    cache = caches[settings.INGRESO_DIRECTORIO.get("CACHE", "default")]
    limitador = LimitadorDeFallos(cache, config.max_fallos_por_cuenta, config.ventana_fallos_segundos)
    return IngresoPorDirectorio(construir_directorio(config), limitador, CuentasDjango())


class DirectorioBackend(ModelBackend):
    """Hereda de ModelBackend solo get_user y los permisos (has_perm, etc.), que dependen del
    auth.User y no de cómo se autenticó; authenticate es propio."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        try:
            usuario = construir_ingreso().autenticar(username, password)
        except IngresoBloqueado:
            raise PermissionDenied from None
        except (DirectorioNoDisponible, ConfiguracionInvalida) as error:
            # ERROR (sin traceback): GlitchTip avisa, pero sin variables locales de LDAP. Devuelve
            # None para que las cuentas locales sigan entrando.
            logger.error("Ingreso por directorio no disponible: %s", error)
            return None
        if usuario is None:
            return None
        if not self.user_can_authenticate(usuario):
            logger.info("Ingreso rechazado para %s: usuario desactivado en Django.", usuario.username)
            return None
        logger.info("Ingreso por directorio: %s.", usuario.username)
        return usuario

    def get_user(self, user_id):
        """Como el de ModelBackend, trayendo el vínculo en la misma consulta (se revisa en cada
        petición, ver user_can_authenticate)."""
        modelo = get_user_model()
        try:
            usuario = modelo._default_manager.select_related("vinculo_directorio").get(pk=user_id)
        except modelo.DoesNotExist:
            return None
        return usuario if self.user_can_authenticate(usuario) else None

    def user_can_authenticate(self, user):
        """
        También lo usa get_user en CADA petición de una sesión abierta por este backend: si después
        del ingreso se borra el vínculo o se lo hace superusuario, la sesión deja de valer (árbitro,
        ronda 1). Un superusuario nunca entra por el directorio, tampoco por una sesión ya abierta.
        """
        return super().user_can_authenticate(user) and hasattr(user, "vinculo_directorio") and not user.is_superuser


class CuentaLocalBackend(ModelBackend):
    """
    ModelBackend para las cuentas LOCALES cuando el directorio está habilitado: rechaza a los
    usuarios vinculados al directorio aunque alguien les haya puesto una clave local en /admin/.
    Un usuario del directorio tiene una sola forma de entrar, y su clave local nunca llega al AD
    (árbitro, ronda 2).
    """

    def user_can_authenticate(self, user):
        return super().user_can_authenticate(user) and not hasattr(user, "vinculo_directorio")
