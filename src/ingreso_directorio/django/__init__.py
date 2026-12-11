"""
Integración de ingreso_directorio con Django. Agregar "ingreso_directorio.django" a INSTALLED_APPS
y armar los ajustes con ingreso_directorio.django.ajustes (ver docs/integrar-en-django.md).

    ajustes.py      Lee DIRECTORIO_* para settings.py y arma AUTHENTICATION_BACKENDS.
    apps.py         Valida la configuración al arrancar si el directorio está habilitado.
    models.py       VinculoDirectorio: marca explícita de «este usuario es del directorio».
    cuentas.py      Adaptador del puerto Cuentas sobre auth.User.
    backend.py      Backends de autenticación (raíz de composición: arma el caso de uso).
    axes.py         Nombre de usuario normalizado para django-axes.
    admin.py        Vínculos con el directorio en /admin/ (solo lectura).
    management/     probar_directorio y vincular_cuenta_directorio.
"""
