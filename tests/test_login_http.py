"""
El ingreso de punta a punta en un proyecto Django mínimo (tests/proyecto): LoginView de Django,
los backends de la librería y django-axes. El directorio es un doble en memoria; contra un AD real, ver
test_integracion_samba.py. GlitchTip: test_glitchtip.py.
"""

import pytest
from django.conf import settings as django_settings
from django.contrib.auth import get_user_model
from django.urls import reverse

from ingreso_directorio.django import backend as modulo_backend
from ingreso_directorio.django.cuentas import CuentasDjango

from dobles import CLAVE_BUENA, DirectorioFalso, cuenta
from fabricas import usuario_con_perfil

pytestmark = pytest.mark.django_db
User = get_user_model()
usuario_para_cuenta = CuentasDjango().usuario_para
CLAVE_LOCAL = "testpass123"

AXES = "axes.backends.AxesStandaloneBackend"
DIRECTORIO = "ingreso_directorio.django.backend.DirectorioBackend"
# Con el directorio habilitado, las cuentas locales van por CuentaLocalBackend (ver ajustes.py).
LOCAL = "ingreso_directorio.django.backend.CuentaLocalBackend"
MODEL_BACKEND = "django.contrib.auth.backends.ModelBackend"


@pytest.fixture
def ad():
    return DirectorioFalso([cuenta("fernanda.delvalle")])


@pytest.fixture
def con_directorio(settings, monkeypatch, ad, tmp_path):
    """La composición REAL (config_actual, caché de Django, CuentasDjango); solo el adaptador LDAP se
    reemplaza por el directorio en memoria."""
    ca = tmp_path / "ca.pem"
    ca.write_text("-")
    settings.INGRESO_DIRECTORIO = {
        **django_settings.INGRESO_DIRECTORIO,
        "HABILITADO": True,
        "SERVIDORES": ("ldaps://dc1.maipu.test",),
        "CA_ARCHIVO": str(ca),
        "USUARIO_SERVICIO": "svc",
        "PASSWORD_SERVICIO": "x",
        "BASE_BUSQUEDA": "DC=maipu,DC=test",
        "GRUPO_DN": "CN=g,DC=maipu,DC=test",
    }
    settings.AUTHENTICATION_BACKENDS = [AXES, DIRECTORIO, LOCAL]
    monkeypatch.setattr(modulo_backend, "construir_directorio", lambda config: ad)
    return ad


def ingresar(client, usuario, clave, ip="10.0.0.1"):
    return client.post(reverse("ingresar"), {"username": usuario, "password": clave}, REMOTE_ADDR=ip)


def entro(respuesta):
    return respuesta.status_code == 302 and respuesta.url == reverse("inicio")


def test_funcionario_entra_con_cualquier_forma_del_usuario(client, con_directorio):
    for forma in ("Fernanda.DelValle", "MAIPU\\fernanda.delvalle", " fernanda.delvalle "):
        assert entro(ingresar(client, forma, CLAVE_BUENA))
        client.logout()
    # Un solo usuario de Django, vinculado al directorio.
    assert User.objects.get(username="fernanda.delvalle").vinculo_directorio


def test_clave_incorrecta_muestra_el_error_generico_del_formulario(client, con_directorio):
    respuesta = ingresar(client, "fernanda.delvalle", "mala")
    assert respuesta.status_code == 200
    assert respuesta.context["form"].errors["__all__"]


def test_usuario_desactivado_en_django_no_entra(client, con_directorio):
    usuario = usuario_para_cuenta(cuenta("fernanda.delvalle"))
    usuario.is_active = False
    usuario.save()
    assert ingresar(client, "fernanda.delvalle", CLAVE_BUENA).status_code == 200


class TestTopePorCuenta:
    def test_desde_varias_ip_no_se_envian_mas_binds_que_el_tope(self, client, con_directorio):
        # axes bloquea por usuario+IP, así que rotar IP lo esquiva; el tope por cuenta no.
        for numero in range(6):
            ingresar(client, "fernanda.delvalle", "mala", ip=f"10.0.0.{numero + 1}")
        assert len(con_directorio.binds) == 3
        # Ni con la clave correcta se consulta al AD mientras dure la ventana.
        assert ingresar(client, "fernanda.delvalle", CLAVE_BUENA, ip="10.0.0.99").status_code == 200
        assert len(con_directorio.binds) == 3

    def test_una_cuenta_local_homonima_entra_siempre_y_no_toca_el_ad(self, client, con_directorio):
        # Regresión (árbitro, MEDIA 4): antes, cada ingreso LOCAL mandaba su clave al AD, sumaba al
        # tope y a la 3.ª vez quedaba bloqueado (el superusuario de emergencia, fuera 30 minutos).
        usuario_con_perfil("fernanda.delvalle", password="clave-local")
        for numero in range(5):
            assert entro(ingresar(client, "fernanda.delvalle", "clave-local", ip=f"10.0.1.{numero}"))
            client.logout()
        assert con_directorio.binds == []


def test_axes_sigue_bloqueando_por_usuario_e_ip(client, con_directorio):
    for _ in range(django_settings.AXES_FAILURE_LIMIT):
        respuesta = ingresar(client, "fernanda.delvalle", "mala")
    assert respuesta.status_code == 429


def test_axes_cuenta_juntas_las_variantes_del_usuario(client, settings):
    # También para cuentas locales: cambiar mayúsculas no da intentos extra.
    nombre = usuario_con_perfil("operador", password=CLAVE_LOCAL).username
    variantes = [nombre, nombre.upper(), f"MAIPU\\{nombre}", nombre.title(), f" {nombre} "]
    for variante in variantes[: settings.AXES_FAILURE_LIMIT]:
        respuesta = ingresar(client, variante, "incorrecta")
    assert respuesta.status_code == 429


class TestCuentasLocales:
    def test_siguen_funcionando_si_estan_habilitadas(self, client, con_directorio):
        local = usuario_con_perfil("operador", password=CLAVE_LOCAL)
        assert entro(ingresar(client, local.username, CLAVE_LOCAL))

    def test_apagadas_no_entran(self, client, con_directorio, settings):
        settings.AUTHENTICATION_BACKENDS = [AXES, DIRECTORIO]
        local = usuario_con_perfil("operador", password=CLAVE_LOCAL)
        assert ingresar(client, local.username, CLAVE_LOCAL).status_code == 200

    def test_un_usuario_del_directorio_no_entra_por_el_login_local(self, client, con_directorio, settings):
        # Quedó sin contraseña usable: ninguna clave le sirve en ModelBackend, ni siquiera la del AD.
        usuario_para_cuenta(cuenta("fernanda.delvalle"))
        settings.AUTHENTICATION_BACKENDS = [AXES, MODEL_BACKEND]
        for clave in (CLAVE_BUENA, "!", CLAVE_LOCAL):
            assert ingresar(client, "fernanda.delvalle", clave).status_code == 200

    def test_un_vinculado_con_clave_local_puesta_en_admin_no_entra_por_ahi(self, client, con_directorio):
        # Regresión (árbitro, ronda 2): entraba por ModelBackend con la clave local, y como el
        # directorio la probaba antes contra el AD, además le sumaba un fallo a su cuenta de Windows.
        usuario = usuario_para_cuenta(cuenta("fernanda.delvalle"))
        usuario.set_password("Local-Distinta-2026!")
        usuario.save()
        assert ingresar(client, "fernanda.delvalle", "Local-Distinta-2026!").status_code == 200
        # Con su clave del AD sí entra (y en ese ingreso se le borra la clave local).
        assert entro(ingresar(client, "fernanda.delvalle", CLAVE_BUENA))
        usuario.refresh_from_db()
        assert not usuario.has_usable_password()


class TestDirectorioCaido:
    def test_las_cuentas_locales_siguen_entrando(self, client, con_directorio):
        con_directorio.caido = True
        local = usuario_con_perfil("operador", password=CLAVE_LOCAL)
        assert entro(ingresar(client, local.username, CLAVE_LOCAL))

    def test_con_valkey_caido_las_cuentas_locales_siguen_entrando(self, client, con_directorio, monkeypatch, registro):
        # Regresión (árbitro, BAJA 6): antes, una caída de la caché daba 500 en TODOS los logins.
        class CacheCaida:
            def __getattr__(self, nombre):
                def falla(*args, **kwargs):
                    raise ConnectionError("Valkey no responde")

                return falla

        monkeypatch.setattr(modulo_backend, "caches", {"default": CacheCaida()})
        assert ingresar(client, "fernanda.delvalle", CLAVE_BUENA).status_code == 200
        assert con_directorio.binds == []  # sin tope no se consulta al AD (falla cerrado)
        assert any("caché" in r.getMessage() for r in registro.records if r.levelname == "ERROR")
        local = usuario_con_perfil("operador", password=CLAVE_LOCAL)
        assert entro(ingresar(client, local.username, CLAVE_LOCAL))

    def test_se_registra_como_error_sin_la_clave(self, client, con_directorio, registro):
        con_directorio.caido = True
        assert ingresar(client, "fernanda.delvalle", CLAVE_BUENA).status_code == 200
        errores = [r for r in registro.records if r.levelname == "ERROR"]
        assert errores and "no disponible" in errores[0].getMessage()
        assert CLAVE_BUENA not in registro.text


class TestSesionAbierta:
    """Regresión (árbitro, ronda 1): get_user revalida en cada petición de una sesión del directorio."""

    def test_desvincular_cierra_la_sesion(self, client, con_directorio):
        assert entro(ingresar(client, "fernanda.delvalle", CLAVE_BUENA))
        assert client.get(reverse("inicio")).content == b"hola fernanda.delvalle"
        User.objects.get(username="fernanda.delvalle").vinculo_directorio.delete()
        assert client.get(reverse("inicio")).content == b"hola "

    def test_cada_peticion_hace_una_sola_consulta_de_usuario(self, client, con_directorio, django_assert_num_queries):
        assert entro(ingresar(client, "fernanda.delvalle", CLAVE_BUENA))
        with django_assert_num_queries(1):  # usuario + vínculo juntos (la sesión va en la caché)
            client.get(reverse("inicio"))

    def test_hacerlo_superusuario_cierra_la_sesion(self, client, con_directorio):
        assert entro(ingresar(client, "fernanda.delvalle", CLAVE_BUENA))
        User.objects.filter(username="fernanda.delvalle").update(is_superuser=True)
        assert client.get(reverse("inicio")).content == b"hola "


def test_la_cache_del_tope_se_elige_con_directorio_cache(client, con_directorio, settings):
    settings.INGRESO_DIRECTORIO = {**settings.INGRESO_DIRECTORIO, "CACHE": "tope"}
    settings.CACHES = {
        **settings.CACHES,
        "tope": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "tope"},
    }
    from django.core.cache import caches

    for numero in range(4):
        ingresar(client, "fernanda.delvalle", "mala", ip=f"10.0.2.{numero}")
    assert len(con_directorio.binds) == 3
    assert any(key.startswith(":1:directorio:fallos:") for key in caches["tope"]._cache)
