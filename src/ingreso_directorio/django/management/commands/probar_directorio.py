"""
Diagnóstico del ingreso por directorio, sin la clave de ningún funcionario:

    python manage.py probar_directorio                     # conexión, cuenta de servicio y política
    python manage.py probar_directorio fernanda.delvalle   # además: ¿esa cuenta puede entrar?

La lógica está en ingreso_directorio.diagnostico; acá solo se muestra. Termina con error si algo
falla: el script de despliegue lo usa como verificación.
"""

from django.core.management.base import BaseCommand, CommandError

from ingreso_directorio.config import variables_desconocidas
from ingreso_directorio.diagnostico import diagnosticar
from ingreso_directorio.dominio import ConfiguracionInvalida, DirectorioNoDisponible

from ...ajustes import config_actual, habilitado
from ...backend import construir_directorio


class Command(BaseCommand):
    help = "Prueba la conexión con el directorio y la calibración del tope de intentos."

    def add_arguments(self, parser):
        parser.add_argument("usuario", nargs="?", help="cuenta a buscar (opcional; no pide clave)")

    def handle(self, *args, usuario=None, **options):
        if not habilitado():
            raise CommandError("El ingreso por directorio no está habilitado (DIRECTORIO_HABILITADO).")
        try:
            config = config_actual()
            informe = diagnosticar(config, construir_directorio(config), usuario)
        except ConfiguracionInvalida as error:
            raise CommandError(str(error)) from None
        except DirectorioNoDisponible as error:
            raise CommandError(f"Directorio no disponible: {error}") from None

        self.stdout.write("Conexión LDAPS y cuenta de servicio: OK.")
        for politica in informe.politicas:
            self.stdout.write(
                f"Política ({politica.origen}): umbral {politica.umbral}, "
                f"olvida fallos tras {politica.ventana_segundos // 60} min."
            )
        for nombre in variables_desconocidas():
            self.stdout.write(self.style.WARNING(f"Aviso: {nombre} no es una variable conocida (¿mal escrita?)."))
        for aviso in informe.avisos:
            self.stdout.write(self.style.WARNING(f"Aviso: {aviso}."))
        if informe.usuario_consultado:
            if informe.cuenta is None:
                self.stdout.write(
                    f"{informe.usuario_consultado}: no existe, está deshabilitada o no está en el grupo de acceso."
                )
            else:
                self.stdout.write(
                    f"{informe.usuario_consultado}: cuenta {informe.cuenta.usuario} habilitada y en el grupo de acceso."
                )
        if not informe.ok:
            raise CommandError("El tope podría bloquear cuentas de Windows: " + "; ".join(informe.problemas) + ".")
        self.stdout.write(self.style.SUCCESS("Ingreso por directorio: OK."))
