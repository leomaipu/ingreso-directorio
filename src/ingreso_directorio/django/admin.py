from django.contrib import admin

from .models import VinculoDirectorio


@admin.register(VinculoDirectorio)
class VinculoDirectorioAdmin(admin.ModelAdmin):
    """
    Quién ingresa con su cuenta de red. Solo lectura: los vínculos los crean el primer ingreso y
    `manage.py vincular_cuenta_directorio`. Borrar uno desvincula al usuario: deja de poder entrar
    por el directorio (y como no tiene clave local, por ningún lado hasta que se le asigne una).
    """

    list_display = ("user", "guid", "creado")
    search_fields = ("user__username", "user__email", "guid")
    list_select_related = ("user",)
    readonly_fields = ("user", "guid", "creado")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
