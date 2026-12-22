"""
Pasa una cuenta LOCAL de Django al ingreso por directorio, conservando sus perfiles y permisos.

El ingreso por directorio nunca entra con una cuenta local, aunque se llame igual que la del AD
(ver ingreso_directorio/django/cuentas.py). Este comando es la forma explícita de hacerlo: crea el vínculo
con el directorio y le quita la contraseña local, así que desde ahí solo entra con su cuenta de red.
Lo mismo hace la acción «Pasar al ingreso con cuenta de red» del admin de usuarios.

    python manage.py vincular_cuenta_directorio fernanda.delvalle

El nombre debe coincidir con el nombre de cuenta del AD (sAMAccountName). Si no coincide, primero
se renombra el usuario en /admin/. Los superusuarios no se vinculan.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from ...cuentas import NoSeVincula, pasar_al_directorio


class Command(BaseCommand):
    help = "Vincula un usuario local al directorio: desde ahí ingresa solo con su cuenta de red."

    def add_arguments(self, parser):
        parser.add_argument("usuario", help="username de Django (= nombre de cuenta del AD)")

    def handle(self, *args, usuario, **options):
        coincidencias = list(get_user_model().objects.filter(username__iexact=usuario)[:2])
        if not coincidencias:
            raise CommandError(f"No existe el usuario {usuario!r}.")
        if len(coincidencias) > 1:
            raise CommandError(f"Hay más de un usuario {usuario!r} (sin distinguir mayúsculas); resolverlo en /admin/.")
        cuenta = coincidencias[0]
        try:
            vinculado = pasar_al_directorio(cuenta)
        except NoSeVincula as error:
            raise CommandError(str(error)) from None
        if not vinculado:
            self.stdout.write(f"{cuenta.username} ya ingresa solo por el directorio.")
            return
        self.stdout.write(
            self.style.SUCCESS(f"{cuenta.username}: desde ahora ingresa solo con su cuenta del directorio.")
        )
