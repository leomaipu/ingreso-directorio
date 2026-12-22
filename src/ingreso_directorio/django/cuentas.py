"""
Adaptador del puerto dominio.Cuentas sobre los usuarios de Django (auth.User) y su vínculo con las
cuentas del directorio.

Regla central: "es cuenta del directorio" es una marca EXPLÍCITA (models.VinculoDirectorio),
no algo que se deduzca de la contraseña. Solo la crean el primer ingreso por directorio, el alta de
usuarios del admin, la acción del admin «Pasar al ingreso con cuenta de red» y el comando
`vincular_cuenta_directorio`. Un usuario sin marca es LOCAL, y el directorio nunca entra
con él aunque se llame igual que una cuenta del AD: si no, quien tuviera en el AD una cuenta
llamada como el superusuario de emergencia entraría con sus permisos.

Además, un superusuario nunca entra por el directorio, aunque esté vinculado: los permisos totales
quedan solo en cuentas locales, bajo control directo de quien administra el sistema.
"""

import logging

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from .models import VinculoDirectorio

logger = logging.getLogger("ingreso_directorio")


def _con_ese_nombre(nombre):
    return list(get_user_model().objects.filter(username__iexact=nombre).select_related("vinculo_directorio")[:2])


def _vinculado(usuario):
    # El acceso inverso lanza RelatedObjectDoesNotExist (subclase de AttributeError) si no hay
    # vínculo; _con_ese_nombre ya lo trae con select_related, sin otra consulta.
    return hasattr(usuario, "vinculo_directorio")


class CuentasDjango:
    """Implementa dominio.Cuentas con auth.User y VinculoDirectorio."""

    def es_local(self, nombre):
        """True si el nombre (sin distinguir mayúsculas) pertenece a un usuario de Django que NO
        está vinculado al directorio, o si es ambiguo."""
        existentes = _con_ese_nombre(nombre)
        if len(existentes) > 1:
            return True
        return bool(existentes) and not _vinculado(existentes[0])

    def usuario_para(self, cuenta):
        """El auth.User vinculado a la cuenta (creándolo y vinculándolo la primera vez), o None si
        el nombre es de una cuenta local, es ambiguo o es un superusuario. Nunca toca is_staff,
        is_superuser ni los perfiles de la aplicación: los permisos se asignan en la app."""
        return _usuario_para(cuenta)


def _usuario_para(cuenta):
    existentes = _con_ese_nombre(cuenta.usuario)
    if len(existentes) > 1:
        logger.warning(
            "Hay más de un usuario de Django llamado %s (sin distinguir mayúsculas); no se vincula.",
            cuenta.usuario,
        )
        return None
    if existentes:
        return _actualizar(existentes[0], cuenta)

    modelo = get_user_model()
    try:
        with transaction.atomic():
            # Sin password: create_user deja la contraseña inutilizable (set_unusable_password).
            usuario = modelo.objects.create_user(username=cuenta.usuario, **_datos(modelo, cuenta))
            VinculoDirectorio.objects.create(user=usuario, guid=cuenta.guid)
    except IntegrityError:
        # Otro ingreso simultáneo de la misma cuenta lo creó primero.
        existentes = _con_ese_nombre(cuenta.usuario)
        return _actualizar(existentes[0], cuenta) if len(existentes) == 1 else None
    logger.info("Usuario de Django creado y vinculado para la cuenta del directorio %s.", cuenta.usuario)
    return usuario


def _actualizar(usuario, cuenta):
    if not _vinculado(usuario):
        logger.warning(
            "La cuenta del directorio %s coincide con una cuenta LOCAL de Django; no se vincula "
            "(ver manage.py vincular_cuenta_directorio).",
            cuenta.usuario,
        )
        return None
    if usuario.is_superuser:
        logger.warning("%s es superusuario: no entra por el directorio, solo con su cuenta local.", cuenta.usuario)
        return None
    vinculo = usuario.vinculo_directorio
    if not vinculo.guid:
        # Vinculado con el comando: se fija el GUID en el primer ingreso.
        vinculo.guid = cuenta.guid
        vinculo.save(update_fields=["guid"])
    elif vinculo.guid != cuenta.guid:
        logger.warning(
            "La cuenta del directorio %s no es la que se vinculó (objectGUID distinto: el nombre se "
            "reutilizó en el AD); no se permite el ingreso. Revisar en /admin/ → Vínculos con el directorio.",
            cuenta.usuario,
        )
        return None

    nuevos = _datos(type(usuario), cuenta)
    cambios = [campo for campo, valor in nuevos.items() if getattr(usuario, campo) != valor]
    for campo in cambios:
        setattr(usuario, campo, nuevos[campo])
    if usuario.has_usable_password():
        # Alguien le puso una clave local (ej. desde /admin/): un usuario del directorio no tiene
        # dos formas de entrar.
        logger.warning("%s tenía clave local; se elimina (ingresa solo por el directorio).", cuenta.usuario)
        usuario.set_unusable_password()
        cambios.append("password")
    if cambios:
        usuario.save(update_fields=cambios)
    return usuario


class NoSeVincula(Exception):
    """El usuario no se puede pasar al directorio; el mensaje dice por qué y qué hacer."""


def pasar_al_directorio(usuario):
    """
    Pasa un usuario LOCAL al ingreso por directorio conservando sus perfiles y permisos: le crea el
    vínculo y le quita la contraseña local. El GUID se fija en su primer ingreso. Devuelve False si
    ya estaba vinculado. Lanza NoSeVincula si es superusuario o si su nombre es ambiguo.

    Lo usan `manage.py vincular_cuenta_directorio` y la acción del admin de usuarios (admin.py).
    """
    if usuario.is_superuser:
        raise NoSeVincula(
            f"{usuario.username} es superusuario: no se vincula al directorio (cualquier cuenta del AD "
            "con ese nombre quedaría con todos los permisos). Quitarle el superusuario primero."
        )
    if _vinculado(usuario):
        return False
    if get_user_model().objects.filter(username__iexact=usuario.username).exclude(pk=usuario.pk).exists():
        raise NoSeVincula(
            f"Hay más de un usuario {usuario.username!r} (sin distinguir mayúsculas); resolverlo en /admin/."
        )
    with transaction.atomic():
        usuario.username = usuario.username.lower()
        usuario.set_unusable_password()
        usuario.save(update_fields=["username", "password"])
        VinculoDirectorio.objects.create(user=usuario)
    logger.info("%s pasa a ingresar solo con su cuenta del directorio.", usuario.username)
    return True


def vincular_nuevo(usuario, cuenta=None):
    """
    Guarda un usuario NUEVO como cuenta del directorio: sin contraseña local y con el vínculo. Si se
    encontró su `cuenta` en el directorio, toma de ahí el nombre, el correo y el GUID; si no (todavía
    no está en el grupo de acceso, o el directorio no respondió), el GUID y los datos se completan en
    su primer ingreso. Lo usa el alta de usuarios del admin (admin.py).
    """
    if cuenta is not None:
        for campo, valor in _datos(type(usuario), cuenta).items():
            setattr(usuario, campo, valor)
    usuario.set_unusable_password()
    with transaction.atomic():
        usuario.save()
        VinculoDirectorio.objects.create(user=usuario, guid=cuenta.guid if cuenta is not None else "")
    logger.info("Usuario de Django %s creado como cuenta del directorio desde el admin.", usuario.username)
    return usuario


def adoptar_si_ya_ingreso(usuario, cuenta=None):
    """
    Tras un IntegrityError al dar de alta `usuario` (aún sin guardar): si ya existe un usuario
    VINCULADO con ese nombre (lo creó su primer ingreso o un alta simultánea), `usuario` pasa a ser
    ese y devuelve True. Devuelve False (no adopta) si el existente es local, o si está vinculado a
    otra cuenta del AD que la `cuenta` encontrada en el alta (GUID distinto).
    """
    existentes = _con_ese_nombre(usuario.username)
    if len(existentes) != 1 or not _vinculado(existentes[0]):
        return False
    guid_existente = existentes[0].vinculo_directorio.guid
    if cuenta is not None and cuenta.guid and guid_existente and guid_existente != cuenta.guid:
        return False
    usuario.pk = existentes[0].pk
    usuario.refresh_from_db()
    return True


def _datos(modelo, cuenta):
    """Nombre, apellido y correo del directorio, recortados al largo de cada campo."""
    valores = {"first_name": cuenta.nombre, "last_name": cuenta.apellido, "email": cuenta.correo}
    return {campo: valor[: modelo._meta.get_field(campo).max_length] for campo, valor in valores.items()}
