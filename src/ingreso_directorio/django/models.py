from django.conf import settings
from django.db import models


class VinculoDirectorio(models.Model):
    """
    Marca un `auth.User` como gestionado por el directorio (ingreso con la cuenta de red). Solo lo
    crean el primer ingreso por directorio, el alta y la acción del admin de usuarios (admin.py) y el
    comando `vincular_cuenta_directorio`. Un usuario SIN esta marca es una cuenta local: el directorio
    nunca entra con él, aunque se llame igual que una cuenta del AD.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="vinculo_directorio",
        verbose_name="Usuario",
    )
    # objectGUID de la cuenta del AD (inmutable). Si se borra la cuenta en el AD y se crea otra con
    # el mismo nombre, el GUID no coincide y la persona nueva NO hereda este usuario ni sus permisos.
    # Vacío solo hasta el primer ingreso de una cuenta vinculada con `vincular_cuenta_directorio`.
    guid = models.CharField(max_length=36, blank=True, verbose_name="objectGUID")
    creado = models.DateTimeField(auto_now_add=True, verbose_name="Vinculado el")

    class Meta:
        verbose_name = "Vínculo con el directorio"
        verbose_name_plural = "Vínculos con el directorio"

    def __str__(self):
        return f"{self.user.get_username()} (directorio)"
