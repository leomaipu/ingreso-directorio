from django.apps import AppConfig
from django.core import checks
from django.core.exceptions import ImproperlyConfigured

from ingreso_directorio.dominio import ConfiguracionInvalida

from .ajustes import config_actual, habilitado, problemas_de_cache


class IngresoDirectorioConfig(AppConfig):
    name = "ingreso_directorio.django"
    label = "ingreso_directorio"
    verbose_name = "Ingreso con cuenta de red"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        # Con el directorio habilitado, la configuración se valida al ARRANCAR (servidores solo
        # ldaps://, CA legible, cuenta de servicio, grupo…) y se arma el adaptador sin conectarse
        # (ldap3 valida por su cuenta cosas como el puerto). Mejor que el despliegue falle a que el
        # primer funcionario que intente entrar reciba un error 500.
        # backend importa los modelos de auth: solo se puede importar con el registro de apps listo.
        from .backend import construir_directorio  # noqa: PLC0415
        from .checks import admin_de_usuarios  # noqa: PLC0415

        checks.register(admin_de_usuarios, checks.Tags.admin)

        if not habilitado():
            return
        # Todos los problemas juntos (configuración y caché), no de a uno por arranque.
        problemas = problemas_de_cache()
        try:
            construir_directorio(config_actual())
        except ConfiguracionInvalida as error:
            problemas.insert(0, str(error))
        if problemas:
            raise ImproperlyConfigured("; ".join(problemas))
