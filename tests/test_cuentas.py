"""Usuarios de Django y su vínculo con el directorio (cuentas.py y vincular_cuenta_directorio)."""

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError

from ingreso_directorio.django.cuentas import CuentasDjango
from ingreso_directorio.django.models import VinculoDirectorio

from dobles import cuenta
from fabricas import usuario as UserFactory  # noqa: N812
from fabricas import usuario_con_perfil

pytestmark = pytest.mark.django_db
User = get_user_model()
es_cuenta_local = CuentasDjango().es_local
usuario_para_cuenta = CuentasDjango().usuario_para


def test_la_primera_vez_crea_el_usuario_vinculado_y_sin_contrasena_local():
    usuario = usuario_para_cuenta(cuenta("fernanda.delvalle"))
    assert usuario.username == "fernanda.delvalle"
    assert (usuario.first_name, usuario.last_name, usuario.email) == (
        "Fernanda",
        "Del Valle",
        "fernanda.delvalle@maipu.test",
    )
    assert VinculoDirectorio.objects.filter(user=usuario).exists()
    # Sin contraseña usable: no puede entrar por el login local, ni tiene permisos de admin.
    assert not usuario.has_usable_password()
    assert not usuario.is_staff and not usuario.is_superuser


def test_las_siguientes_veces_reusa_y_actualiza_los_datos():
    primero = usuario_para_cuenta(cuenta("fernanda.delvalle"))
    segundo = usuario_para_cuenta(cuenta("fernanda.delvalle", apellido="Del Valle Godoy", correo="fdv@maipu.test"))
    assert segundo.pk == primero.pk
    segundo.refresh_from_db()
    assert (segundo.last_name, segundo.email) == ("Del Valle Godoy", "fdv@maipu.test")
    assert User.objects.count() == 1


def test_conserva_los_perfiles_y_permisos_asignados_en_la_app():
    usuario = usuario_para_cuenta(cuenta("fernanda.delvalle"))
    usuario.groups.create(name="operadores")
    usuario.is_staff = True
    usuario.save()
    otra_vez = usuario_para_cuenta(cuenta("fernanda.delvalle", nombre="Fer"))
    otra_vez.refresh_from_db()
    assert list(otra_vez.groups.values_list("name", flat=True)) == ["operadores"] and otra_vez.is_staff


def test_una_clave_local_puesta_despues_se_elimina():
    usuario = usuario_para_cuenta(cuenta("fernanda.delvalle"))
    usuario.set_password("una-clave-local")
    usuario.save()
    usuario_para_cuenta(cuenta("fernanda.delvalle"))
    usuario.refresh_from_db()
    assert not usuario.has_usable_password()


class TestNuncaEntraConUnaCuentaLocal:
    def test_superusuario_local_con_contrasena(self):
        User.objects.create_superuser("admin", "admin@example.com", "clave-local-larga")
        assert es_cuenta_local("admin")
        assert usuario_para_cuenta(cuenta("admin")) is None
        assert User.objects.get(username="admin").check_password("clave-local-larga")  # intacto

    def test_superusuario_sin_contrasena_usable(self):
        # Regresión (árbitro, MEDIA 3): createsuperuser --noinput o el admin con "autenticación por
        # contraseña: deshabilitada" crean superusuarios sin clave usable. La regla anterior ("sin
        # clave usable = del directorio") se los entregaba a la cuenta homónima del AD.
        User.objects.create_superuser("admin", "admin@example.com", password=None)
        assert es_cuenta_local("admin")
        assert usuario_para_cuenta(cuenta("admin")) is None

    def test_cualquier_usuario_sin_vinculo(self):
        usuario = User.objects.create(username="fernanda.delvalle")
        usuario.set_unusable_password()
        usuario.save()
        assert usuario_para_cuenta(cuenta("fernanda.delvalle")) is None

    def test_sin_distinguir_mayusculas(self):
        UserFactory(username="Fernanda.DelValle")
        assert es_cuenta_local("fernanda.delvalle")
        assert usuario_para_cuenta(cuenta("fernanda.delvalle")) is None
        assert User.objects.count() == 1

    def test_nombres_ambiguos(self):
        for nombre in ("fernanda", "FERNANDA"):
            VinculoDirectorio.objects.create(user=User.objects.create(username=nombre))
        assert es_cuenta_local("fernanda")
        assert usuario_para_cuenta(cuenta("fernanda")) is None

    def test_un_vinculado_promovido_a_superusuario_no_entra_por_el_directorio(self):
        usuario = usuario_para_cuenta(cuenta("fernanda.delvalle"))
        usuario.is_superuser = True
        usuario.save()
        assert usuario_para_cuenta(cuenta("fernanda.delvalle")) is None


class TestIdentificadorInmutable:
    def test_el_vinculo_guarda_el_objectguid(self):
        datos = cuenta("fernanda.delvalle")
        assert usuario_para_cuenta(datos).vinculo_directorio.guid == datos.guid

    def test_otra_cuenta_con_el_mismo_nombre_no_hereda_el_usuario(self):
        # Regresión (árbitro, ronda 2): cuenta borrada en el AD y nombre reutilizado por otra persona.
        usuario_para_cuenta(cuenta("jperez"))
        otra_persona = cuenta("jperez", guid="11111111-2222-3333-4444-555555555555", nombre="Jorge")
        assert usuario_para_cuenta(otra_persona) is None
        assert User.objects.get(username="jperez").first_name != "Jorge"

    def test_vinculado_con_el_comando_fija_el_guid_en_el_primer_ingreso(self):
        UserFactory(username="fernanda.delvalle")
        call_command("vincular_cuenta_directorio", "fernanda.delvalle")
        assert VinculoDirectorio.objects.get().guid == ""
        datos = cuenta("fernanda.delvalle")
        assert usuario_para_cuenta(datos) is not None
        assert VinculoDirectorio.objects.get().guid == datos.guid
        # Desde ahí, otro GUID ya no entra.
        assert usuario_para_cuenta(cuenta("fernanda.delvalle", guid="ffffffff-0000-0000-0000-000000000000")) is None


def test_un_nombre_libre_no_es_cuenta_local():
    assert not es_cuenta_local("nadie")
    assert not es_cuenta_local(usuario_para_cuenta(cuenta("fernanda.delvalle")).username)


def test_recorta_datos_largos_al_largo_del_campo():
    usuario = usuario_para_cuenta(cuenta("larga", nombre="N" * 400, apellido="A" * 400))
    assert len(usuario.first_name) == User._meta.get_field("first_name").max_length


class TestComandoVincular:
    def test_vincula_quita_la_contrasena_local_y_conserva_el_perfil(self):
        local = usuario_con_perfil("Fernanda.DelValle", password="clave-local-larga")
        call_command("vincular_cuenta_directorio", "fernanda.delvalle")
        usuario = User.objects.get(pk=local.pk)
        assert usuario.username == "fernanda.delvalle"
        assert not usuario.has_usable_password()
        assert VinculoDirectorio.objects.filter(user=usuario).exists()
        # Desde ahora el directorio sí lo reconoce, con su perfil de siempre.
        assert usuario_para_cuenta(cuenta("fernanda.delvalle")).groups.filter(name="operadores").exists()

    def test_no_vincula_superusuarios(self):
        User.objects.create_superuser("admin", "admin@example.com", "clave-local-larga")
        with pytest.raises(CommandError, match="superusuario"):
            call_command("vincular_cuenta_directorio", "admin")
        assert User.objects.get(username="admin").has_usable_password()
        assert not VinculoDirectorio.objects.exists()

    def test_usuario_inexistente(self):
        with pytest.raises(CommandError, match="No existe"):
            call_command("vincular_cuenta_directorio", "nadie")

    def test_es_idempotente(self):
        UserFactory(username="fernanda.delvalle")
        call_command("vincular_cuenta_directorio", "fernanda.delvalle")
        call_command("vincular_cuenta_directorio", "fernanda.delvalle")
        assert VinculoDirectorio.objects.count() == 1
