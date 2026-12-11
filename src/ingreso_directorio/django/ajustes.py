"""
Ajustes de Django para el ingreso por directorio. Se puede importar desde settings.py: no toca
modelos, el registro de apps ni LDAP (django.conf.settings es perezoso: no se lee al importar).

En settings.py (después de cargar el .env):

    from ingreso_directorio.django.ajustes import ajustes_desde_entorno, backends_de_autenticacion

    INGRESO_DIRECTORIO = ajustes_desde_entorno()
    AUTHENTICATION_BACKENDS = [
        "axes.backends.AxesStandaloneBackend",  # o AxesBackend: SIEMPRE primero
        *backends_de_autenticacion(INGRESO_DIRECTORIO),
    ]
    AXES_USERNAME_CALLABLE = "ingreso_directorio.django.axes.usuario_para_axes"
"""

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from ingreso_directorio.config import ConfigDirectorio, leer_entorno
from ingreso_directorio.dominio import ConfiguracionInvalida

BACKEND_DIRECTORIO = "ingreso_directorio.django.backend.DirectorioBackend"
BACKEND_CUENTAS_LOCALES = "ingreso_directorio.django.backend.CuentaLocalBackend"
BACKEND_DJANGO = "django.contrib.auth.backends.ModelBackend"

# Cachés aptas para el tope de intentos: COMPARTIDAS entre procesos y nodos y con incremento atómico.
# LocMem (una por proceso: con 4 workers, 4 topes), Dummy (no guarda nada), FileBased y Database
# (incr no atómico) dejarían pasar más claves erróneas que el umbral del AD (árbitro, ronda 1).
CACHES_COMPARTIDAS = frozenset(
    {
        "django.core.cache.backends.redis.RedisCache",  # Valkey o Redis
        "django_redis.cache.RedisCache",
    }
)


def ajustes_desde_entorno(entorno=None):
    """Las variables DIRECTORIO_* tipadas (ver config.leer_entorno), para INGRESO_DIRECTORIO."""
    try:
        return leer_entorno(entorno)
    except ConfiguracionInvalida as error:
        raise ImproperlyConfigured(str(error)) from None


def backends_de_autenticacion(ajustes):
    """
    Los backends REALES, en orden, para poner después del de django-axes:

    - Directorio habilitado: DirectorioBackend y, si DIRECTORIO_CUENTAS_LOCALES, CuentaLocalBackend
      (un ModelBackend que rechaza a los usuarios vinculados al directorio).
    - Directorio apagado: el ModelBackend de siempre. Así, instalar la librería no cierra las
      sesiones abiertas (Django guarda en la sesión la ruta del backend que autenticó).

    Lanza ImproperlyConfigured si nadie podría iniciar sesión.
    """
    habilitado = bool(ajustes.get("HABILITADO", False))
    backends = [BACKEND_DIRECTORIO] if habilitado else []
    if ajustes.get("CUENTAS_LOCALES", True):
        backends.append(BACKEND_CUENTAS_LOCALES if habilitado else BACKEND_DJANGO)
    if not backends:
        raise ImproperlyConfigured(
            "Con DIRECTORIO_HABILITADO=false y DIRECTORIO_CUENTAS_LOCALES=false nadie podría iniciar sesión."
        )
    return backends


def habilitado():
    """True si el ingreso por directorio está habilitado en settings.INGRESO_DIRECTORIO."""
    return bool(getattr(settings, "INGRESO_DIRECTORIO", {}).get("HABILITADO", False))


def problemas_de_cache():
    """Problemas de la caché que usará el tope (DIRECTORIO_CACHE, por defecto "default")."""
    alias = settings.INGRESO_DIRECTORIO.get("CACHE", "default")
    definicion = getattr(settings, "CACHES", {}).get(alias)
    if definicion is None:
        return [f"DIRECTORIO_CACHE: no hay una caché «{alias}» en CACHES"]
    if definicion.get("BACKEND") not in CACHES_COMPARTIDAS:
        return [
            f"DIRECTORIO_CACHE: la caché «{alias}» ({definicion.get('BACKEND')}) no es compartida y atómica; "
            "el tope de intentos exige Valkey/Redis (django.core.cache.backends.redis.RedisCache)"
        ]
    return []


def config_actual():
    """ConfigDirectorio validada desde settings.INGRESO_DIRECTORIO. Lanza ConfiguracionInvalida."""
    return ConfigDirectorio.desde_mapa(settings.INGRESO_DIRECTORIO)
