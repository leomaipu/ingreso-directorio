"""
Alta de funcionarios en /admin/ (admin.py) y el chequeo ingreso_directorio.W001 (checks.py).

El defecto que corrige (MaiReservas, 22-12-2026): con el directorio habilitado, «Agregar usuario» del
admin de Django creaba una cuenta LOCAL con clave. El directorio nunca entra con una cuenta local
(cuentas.py), así que el funcionario no podía ingresar con su cuenta de red.
"""

import pytest
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Permission
from django.contrib.messages import get_messages
from django.urls import reverse

from ingreso_directorio.django import admin as modulo_admin
from ingreso_directorio.django.admin import CuentasDelDirectorioAdminMixin, UsuarioAdmin, usa_cuentas_del_directorio
from ingreso_directorio.django.checks import admin_de_usuarios
from ingreso_directorio.django.cuentas import CuentasDjango
from ingreso_directorio.django.models import VinculoDirectorio

from dobles import CLAVE_BUENA, LOCAL, MODEL_BACKEND, cuenta
from fabricas import usuario as UserFactory  # noqa: N812
from fabricas import usuario_con_perfil

pytestmark = pytest.mark.django_db
User = get_user_model()
ALTA = reverse("admin:auth_user_add")
LISTA = reverse("admin:auth_user_changelist")


@pytest.fixture
def admin_cliente(client, settings):
    """Un superusuario local con sesión en /admin/."""
    jefe = User.objects.create_superuser("jefa", "jefa@maipu.test", "Clave-De-Emergencia-1!")
    backend = LOCAL if MODEL_BACKEND not in settings.AUTHENTICATION_BACKENDS else MODEL_BACKEND
    client.force_login(jefe, backend=backend)
    return client


def alta(cliente, texto):
    return cliente.post(ALTA, {"username": texto, "_save": "Guardar"})


def mensajes(respuesta):
    return [str(m) for m in get_messages(respuesta.wsgi_request)]


def errores_del_formulario(respuesta):
    return respuesta.context["adminform"].form.errors["username"]


def test_el_admin_de_usuarios_de_serie_se_reemplaza_solo():
    assert type(admin.site.get_model_admin(User)) is UsuarioAdmin
    assert usa_cuentas_del_directorio()


class TestAltaConDirectorio:
    def test_el_formulario_pide_solo_la_cuenta_de_red(self, con_directorio, admin_cliente):
        html = admin_cliente.get(ALTA).content.decode()
        assert 'name="username"' in html
        assert 'name="password1"' not in html and 'name="usable_password"' not in html

    def test_crea_la_cuenta_del_directorio_con_los_datos_del_ad(self, con_directorio, admin_cliente):
        respuesta = alta(admin_cliente, "MAIPU\\Fernanda.DelValle")
        assert respuesta.status_code == 302
        creado = User.objects.get(username="fernanda.delvalle")
        assert not creado.has_usable_password()
        assert creado.vinculo_directorio.guid == cuenta("fernanda.delvalle").guid
        assert (creado.first_name, creado.email) == ("Fernanda", "fernanda.delvalle@maipu.test")
        assert not (creado.is_staff or creado.is_superuser)
        # Se buscó con la cuenta de servicio: ningún bind con la clave del funcionario.
        assert con_directorio.binds == []
        assert mensajes(respuesta) and not any("no podrá ingresar" in m for m in mensajes(respuesta))

    def test_la_persona_creada_en_el_admin_entra_con_su_cuenta_de_red(self, con_directorio, admin_cliente, client):
        alta(admin_cliente, "fernanda.delvalle")
        admin_cliente.logout()
        respuesta = client.post(reverse("ingresar"), {"username": "fernanda.delvalle", "password": CLAVE_BUENA})
        assert respuesta.status_code == 302 and respuesta.url == reverse("inicio")

    def test_aunque_lleguen_campos_de_clave_no_crea_una_cuenta_local(self, con_directorio, admin_cliente, client):
        """El caso de producción: el alta de Django con clave dejaba una cuenta local, y el directorio no entraba."""
        clave = "Clave-Local-Del-Admin-1"
        datos = {"username": "fernanda.delvalle", "usable_password": "true", "password1": clave, "password2": clave}
        admin_cliente.post(ALTA, {**datos, "_save": "Guardar"})
        creado = User.objects.get(username="fernanda.delvalle")
        assert not creado.has_usable_password() and hasattr(creado, "vinculo_directorio")
        admin_cliente.logout()
        respuesta = client.post(reverse("ingresar"), {"username": "fernanda.delvalle", "password": CLAVE_BUENA})
        assert respuesta.status_code == 302

    def test_si_aun_no_esta_en_el_grupo_la_crea_y_avisa(self, con_directorio, admin_cliente, client):
        respuesta = alta(admin_cliente, "pamela.bravo")
        creado = User.objects.get(username="pamela.bravo")
        assert creado.vinculo_directorio.guid == "" and not creado.has_usable_password()
        assert any("no podrá ingresar hasta que Operaciones" in m for m in mensajes(respuesta))
        # Cuando Operaciones la agrega al grupo, entra y se fija su GUID.
        con_directorio.cuentas["pamela.bravo"] = cuenta("pamela.bravo", nombre="Pamela", apellido="Bravo")
        admin_cliente.logout()
        client.post(reverse("ingresar"), {"username": "pamela.bravo", "password": CLAVE_BUENA})
        creado.vinculo_directorio.refresh_from_db()
        assert creado.vinculo_directorio.guid == cuenta("pamela.bravo").guid

    def test_con_el_directorio_caido_la_crea_y_avisa(self, con_directorio, admin_cliente):
        con_directorio.caido = True
        respuesta = alta(admin_cliente, "camila.yanez")
        assert VinculoDirectorio.objects.filter(user__username="camila.yanez", guid="").exists()
        assert any("no se pudo consultar al directorio" in m for m in mensajes(respuesta))

    def test_un_correo_se_traduce_a_la_cuenta_si_el_directorio_lo_conoce(self, con_directorio, admin_cliente):
        con_directorio.upn["fdelvalle@maipu.cl"] = "fernanda.delvalle"
        alta(admin_cliente, "FDelValle@maipu.cl")
        assert User.objects.filter(username="fernanda.delvalle").exists()

    def test_un_correo_que_el_directorio_no_conoce_se_rechaza(self, con_directorio, admin_cliente):
        respuesta = alta(admin_cliente, "nadie@maipu.cl")
        assert respuesta.status_code == 200
        assert "sin @" in errores_del_formulario(respuesta)[0]
        assert not User.objects.exclude(username="jefa").exists()

    @pytest.mark.parametrize("texto", ["   ", "MAIPU\\", "ana\u200b"])
    def test_un_nombre_inusable_se_rechaza(self, con_directorio, admin_cliente, texto):
        respuesta = alta(admin_cliente, texto)
        assert respuesta.status_code == 200
        assert not User.objects.exclude(username="jefa").exists()

    def test_no_duplica_un_usuario_existente_sin_distinguir_mayusculas(self, con_directorio, admin_cliente):
        UserFactory("fernanda.delvalle")
        respuesta = alta(admin_cliente, "Fernanda.DelValle")
        assert "Ya existe" in errores_del_formulario(respuesta)[0]
        assert User.objects.filter(username__iexact="fernanda.delvalle").count() == 1

    def test_no_vincula_dos_usuarios_a_la_misma_cuenta_del_ad(self, con_directorio, admin_cliente):
        otro = UserFactory("f.delvalle.antigua")
        VinculoDirectorio.objects.create(user=otro, guid=cuenta("fernanda.delvalle").guid)
        respuesta = alta(admin_cliente, "fernanda.delvalle")
        assert "ya está vinculada" in errores_del_formulario(respuesta)[0]
        assert not User.objects.filter(username="fernanda.delvalle").exists()

    def test_el_mensaje_muestra_a_quien_encontro_el_ad(self, con_directorio, admin_cliente):
        respuesta = alta(admin_cliente, "fernanda.delvalle")
        assert any("Fernanda Del Valle <fernanda.delvalle@maipu.test>" in m for m in mensajes(respuesta))

    def test_con_el_ad_caido_un_correo_se_rechaza_diciendo_que_no_respondio(self, con_directorio, admin_cliente):
        con_directorio.caido = True
        respuesta = alta(admin_cliente, "fernanda.delvalle@maipu.cl")
        assert "No se pudo consultar al directorio" in errores_del_formulario(respuesta)[0]

    def test_si_la_persona_ingresa_mientras_se_la_da_de_alta_se_adopta_su_usuario(
        self, con_directorio, admin_cliente, monkeypatch
    ):
        vincular_real = modulo_admin.vincular_nuevo

        def ingresa_justo_antes(usuario, encontrada):
            CuentasDjango().usuario_para(cuenta("fernanda.delvalle"))  # su primer ingreso gana la carrera
            return vincular_real(usuario, encontrada)

        monkeypatch.setattr(modulo_admin, "vincular_nuevo", ingresa_justo_antes)
        respuesta = alta(admin_cliente, "fernanda.delvalle")
        assert respuesta.status_code == 302
        assert User.objects.filter(username="fernanda.delvalle").count() == 1
        assert any("ya existía" in m for m in mensajes(respuesta))
        assert not LogEntry.objects.filter(object_repr="fernanda.delvalle").exists()

    def test_no_adopta_un_usuario_vinculado_a_otra_cuenta_del_ad(self, con_directorio, admin_cliente, monkeypatch):
        vincular_real = modulo_admin.vincular_nuevo

        def aparece_otro(usuario, encontrada):
            otro = UserFactory("fernanda.delvalle")
            VinculoDirectorio.objects.create(user=otro, guid="otro-guid")
            return vincular_real(usuario, encontrada)

        monkeypatch.setattr(modulo_admin, "vincular_nuevo", aparece_otro)
        admin_cliente.raise_request_exception = False
        assert alta(admin_cliente, "fernanda.delvalle").status_code == 500

    def test_la_lista_muestra_como_ingresa_cada_uno(self, con_directorio, admin_cliente):
        alta(admin_cliente, "fernanda.delvalle")
        html = admin_cliente.get(LISTA).content.decode()
        assert "Cuenta de red" in html and "Clave local" in html

    def test_editar_un_usuario_sigue_siendo_el_formulario_de_django(self, con_directorio, admin_cliente):
        usuario = UserFactory("ana")
        html = admin_cliente.get(reverse("admin:auth_user_change", args=[usuario.pk])).content.decode()
        assert 'name="first_name"' in html and 'name="is_active"' in html


class TestAltaSinDirectorio:
    def test_es_la_de_django_y_crea_una_cuenta_local(self, admin_cliente):
        html = admin_cliente.get(ALTA).content.decode()
        assert 'name="password1"' in html
        admin_cliente.post(
            ALTA,
            {
                "username": "local",
                "usable_password": "true",
                "password1": "Una-Clave-Larga-9",
                "password2": "Una-Clave-Larga-9",
            },
        )
        creado = User.objects.get(username="local")
        assert creado.has_usable_password() and not hasattr(creado, "vinculo_directorio")

    def test_no_ofrece_pasar_al_directorio_ni_cambia_la_lista(self, admin_cliente):
        UserFactory("ana")
        html = admin_cliente.get(LISTA).content.decode()
        assert "pasar_al_directorio" not in html and "Ingresa con" not in html


class TestAccionPasarAlDirectorio:
    def accion(self, cliente, *usuarios):
        return cliente.post(
            LISTA, {"action": "pasar_al_directorio", "_selected_action": [u.pk for u in usuarios]}, follow=True
        )

    def test_pasa_una_cuenta_local_conservando_sus_perfiles(self, con_directorio, admin_cliente):
        local = usuario_con_perfil("Ana.Perez", password="Clave-Local-123")
        respuesta = self.accion(admin_cliente, local)
        local.refresh_from_db()
        assert local.username == "ana.perez" and not local.has_usable_password()
        assert hasattr(local, "vinculo_directorio") and local.groups.filter(name="operadores").exists()
        assert any("ana.perez" in m for m in mensajes(respuesta))

    def test_no_pasa_superusuarios(self, con_directorio, admin_cliente):
        jefa = User.objects.get(username="jefa")
        respuesta = self.accion(admin_cliente, jefa)
        jefa.refresh_from_db()
        assert jefa.has_usable_password() and not hasattr(jefa, "vinculo_directorio")
        assert any("superusuario" in m for m in mensajes(respuesta))

    def test_quien_solo_puede_ver_usuarios_no_la_tiene_ni_la_puede_forzar(self, con_directorio, client):
        lector = UserFactory("lector", is_staff=True)
        lector.user_permissions.add(Permission.objects.get(codename="view_user"))
        operador = UserFactory("operador", password="Clave-Local-123", is_staff=True)
        client.force_login(lector, backend=LOCAL)
        assert "pasar_al_directorio" not in client.get(LISTA).content.decode()
        self.accion(client, operador)
        operador.refresh_from_db()
        assert operador.has_usable_password() and not hasattr(operador, "vinculo_directorio")

    def test_se_ofrece_aunque_la_clase_defina_sus_acciones(self, con_directorio, admin_cliente, rf):
        propia = type("PropioAdmin", (CuentasDelDirectorioAdminMixin, UserAdmin), {"actions": []})(User, admin.site)
        peticion = rf.get(LISTA)
        peticion.user = User.objects.get(username="jefa")
        assert "pasar_al_directorio" in propia.get_actions(peticion)

    @pytest.mark.parametrize("acciones", [None, "popup"])
    def test_no_aparece_en_popups_ni_si_la_clase_las_apago(self, con_directorio, admin_cliente, rf, acciones):
        propia = type("PropioAdmin", (CuentasDelDirectorioAdminMixin, UserAdmin), {})(User, admin.site)
        if acciones is None:
            propia.actions = None
        peticion = rf.get(LISTA, {"_popup": "1"} if acciones == "popup" else {})
        peticion.user = User.objects.get(username="jefa")
        assert "pasar_al_directorio" not in propia.get_actions(peticion)

    def test_no_pasa_un_nombre_ambiguo(self, con_directorio, admin_cliente):
        UserFactory("ana")
        mayus = UserFactory("Ana", password="Clave-Local-123")
        self.accion(admin_cliente, mayus)
        mayus.refresh_from_db()
        assert mayus.username == "Ana" and mayus.has_usable_password()


class TestChequeoW001:
    def test_avisa_si_un_useradmin_propio_crearia_cuentas_locales(self, con_directorio, monkeypatch):
        sitio = admin.AdminSite()
        sitio.register(User, type("PropioAdmin", (UserAdmin,), {}))
        monkeypatch.setattr(admin, "site", sitio)
        assert [a.id for a in admin_de_usuarios(None)] == ["ingreso_directorio.W001"]

    def test_no_avisa_con_el_mixin(self, con_directorio):
        assert admin_de_usuarios(None) == []

    def test_no_avisa_con_el_directorio_apagado(self, monkeypatch):
        sitio = admin.AdminSite()
        sitio.register(User, UserAdmin)
        monkeypatch.setattr(admin, "site", sitio)
        assert admin_de_usuarios(None) == []
