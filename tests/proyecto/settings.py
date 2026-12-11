"""Proyecto Django mínimo para probar la integración (no es una app real)."""

import os
import tempfile

from ingreso_directorio.django.ajustes import ajustes_desde_entorno, backends_de_autenticacion

SECRET_KEY = "solo-pruebas"  # noqa: S105
DEBUG = False
ALLOWED_HOSTS = ["testserver"]
USE_TZ = True

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "axes",
    "ingreso_directorio.django",
]
MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "axes.middleware.AxesMiddleware",
]
ROOT_URLCONF = "proyecto.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [os.path.join(os.path.dirname(__file__), "plantillas")],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
DATABASES = {
    "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": os.path.join(tempfile.gettempdir(), "id.sqlite3")}
}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# Lo mismo que hará cada aplicación real (ver docs/integrar-en-django.md).
INGRESO_DIRECTORIO = ajustes_desde_entorno({})
AUTHENTICATION_BACKENDS = ["axes.backends.AxesStandaloneBackend", *backends_de_autenticacion(INGRESO_DIRECTORIO)]
AXES_USERNAME_CALLABLE = "ingreso_directorio.django.axes.usuario_para_axes"
AXES_FAILURE_LIMIT = 5
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
LOGIN_URL = "ingresar"
LOGIN_REDIRECT_URL = "inicio"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "loggers": {"ingreso_directorio": {"level": "DEBUG", "propagate": True}},
}
SESSION_ENGINE = "django.contrib.sessions.backends.cache"
