"""Ayudas para crear usuarios de Django en las pruebas (sin dependencias externas)."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group


def usuario(username="usuario", password=None, **datos):
    """Usuario local; sin `password`, con clave inutilizable."""
    return get_user_model().objects.create_user(username=username, password=password, **datos)


def usuario_con_perfil(username="usuario", password=None):
    """Usuario local con un «perfil» de la app anfitriona (acá, un grupo de Django)."""
    creado = usuario(username, password)
    grupo, _ = Group.objects.get_or_create(name="operadores")
    creado.groups.add(grupo)
    return creado
