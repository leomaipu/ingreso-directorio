"""Lectura de DIRECTORIO_* (config.leer_entorno) y ajustes de Django (django/ajustes.py, apps.py)."""

import pytest
from django.apps import apps
from django.core.exceptions import ImproperlyConfigured
from django.test import RequestFactory

from ingreso_directorio.config import ConfigDirectorio, leer_entorno, variables_desconocidas
from ingreso_directorio.django import ajustes
from ingreso_directorio.django.axes import usuario_para_axes
from ingreso_directorio.dominio import ConfiguracionInvalida


class TestLeerEntorno:
    def test_sin_variables_quedan_los_valores_por_defecto(self):
        valores = leer_entorno({})
        assert valores["HABILITADO"] is False and valores["CUENTAS_LOCALES"] is True
        assert valores["SERVIDORES"] == () and valores["MAX_FALLOS_POR_CUENTA"] == 3
        assert valores["FALLOS_OTRAS_APLICACIONES"] == 0

    def test_convierte_cada_tipo(self):
        valores = leer_entorno(
            {
                "DIRECTORIO_HABILITADO": " Sí ",
                "DIRECTORIO_GRUPOS_ANIDADOS": "false",
                "DIRECTORIO_SERVIDORES": "ldaps://maipudc.maipu.cl, ldaps://maipudc2.maipu.cl,,",
                "DIRECTORIO_TIMEOUT_SEGUNDOS": "2.5",
                "DIRECTORIO_MAX_FALLOS_POR_CUENTA": "2",
                "DIRECTORIO_GRUPO_DN": " CN=reservas.maipu,OU=Reservas,DC=maipu,DC=cl ",
            }
        )
        assert valores["HABILITADO"] is True and valores["GRUPOS_ANIDADOS"] is False
        assert valores["SERVIDORES"] == ("ldaps://maipudc.maipu.cl", "ldaps://maipudc2.maipu.cl")
        assert valores["TIMEOUT_SEGUNDOS"] == 2.5 and valores["MAX_FALLOS_POR_CUENTA"] == 2
        assert valores["GRUPO_DN"] == "CN=reservas.maipu,OU=Reservas,DC=maipu,DC=cl"

    def test_valores_ilegibles_se_reportan_juntos_y_sin_mostrar_el_valor(self):
        with pytest.raises(ConfiguracionInvalida) as error:
            leer_entorno(
                {
                    "DIRECTORIO_HABILITADO": "quizas-secreto",
                    "DIRECTORIO_MAX_FALLOS_POR_CUENTA": "tres",
                    "DIRECTORIO_TIMEOUT_SEGUNDOS": "x",
                }
            )
        mensaje = str(error.value)
        for nombre in ("HABILITADO", "MAX_FALLOS_POR_CUENTA", "TIMEOUT_SEGUNDOS"):
            assert f"DIRECTORIO_{nombre}" in mensaje
        assert "secreto" not in mensaje and "tres" not in mensaje

    def test_desde_entorno_valida_todo(self, tmp_path):
        ca = tmp_path / "ca.pem"
        ca.write_text("-")
        config = ConfigDirectorio.desde_entorno(
            {
                "DIRECTORIO_SERVIDORES": "ldaps://maipudc.maipu.cl",
                "DIRECTORIO_CA_ARCHIVO": str(ca),
                "DIRECTORIO_USUARIO_SERVICIO": "svc@maipu.cl",
                "DIRECTORIO_CLAVE_SERVICIO": "clave-de-servicio",
                "DIRECTORIO_BASE_BUSQUEDA": "DC=maipu,DC=cl",
                "DIRECTORIO_GRUPO_DN": "CN=g,DC=maipu,DC=cl",
                "DIRECTORIO_FALLOS_OTRAS_APLICACIONES": "2",
            }
        )
        assert config.fallos_otras_aplicaciones == 2
        assert "clave-de-servicio" not in repr(config)

    def test_otras_aplicaciones_no_puede_ser_negativo(self):
        with pytest.raises(ConfiguracionInvalida, match="FALLOS_OTRAS_APLICACIONES"):
            ConfigDirectorio.desde_entorno({"DIRECTORIO_FALLOS_OTRAS_APLICACIONES": "-1"})


class TestBackends:
    def test_apagado_deja_el_model_backend_de_siempre(self):
        assert ajustes.backends_de_autenticacion({"HABILITADO": False}) == [ajustes.BACKEND_DJANGO]

    def test_habilitado_con_cuentas_locales(self):
        assert ajustes.backends_de_autenticacion({"HABILITADO": True, "CUENTAS_LOCALES": True}) == [
            ajustes.BACKEND_DIRECTORIO,
            ajustes.BACKEND_CUENTAS_LOCALES,
        ]

    def test_habilitado_sin_cuentas_locales(self):
        valores = {"HABILITADO": True, "CUENTAS_LOCALES": False}
        assert ajustes.backends_de_autenticacion(valores) == [ajustes.BACKEND_DIRECTORIO]

    def test_sin_ninguna_forma_de_entrar_no_arranca(self):
        with pytest.raises(ImproperlyConfigured, match="nadie podría iniciar sesión"):
            ajustes.backends_de_autenticacion({"HABILITADO": False, "CUENTAS_LOCALES": False})

    def test_ajustes_desde_entorno_traduce_el_error_a_django(self):
        with pytest.raises(ImproperlyConfigured, match="DIRECTORIO_HABILITADO"):
            ajustes.ajustes_desde_entorno({"DIRECTORIO_HABILITADO": "talvez"})


class TestValidacionAlArrancar:
    def test_apagado_no_valida_nada(self, settings):
        settings.INGRESO_DIRECTORIO = {**settings.INGRESO_DIRECTORIO, "HABILITADO": False}
        apps.get_app_config("ingreso_directorio").ready()

    def test_habilitado_y_mal_configurado_no_arranca(self, settings):
        settings.INGRESO_DIRECTORIO = {**settings.INGRESO_DIRECTORIO, "HABILITADO": True}
        with pytest.raises(ImproperlyConfigured, match="DIRECTORIO_SERVIDORES está vacío"):
            apps.get_app_config("ingreso_directorio").ready()

    def test_habilitado_y_bien_configurado_arranca(self, settings, tmp_path):
        ca = tmp_path / "ca.pem"
        ca.write_text("-")
        settings.INGRESO_DIRECTORIO = {
            **settings.INGRESO_DIRECTORIO,
            "HABILITADO": True,
            "SERVIDORES": ("ldaps://dc1.maipu.test",),
            "CA_ARCHIVO": str(ca),
            "USUARIO_SERVICIO": "svc",
            "PASSWORD_SERVICIO": "x",
            "BASE_BUSQUEDA": "DC=maipu,DC=test",
            "GRUPO_DN": "CN=g,DC=maipu,DC=test",
        }
        settings.CACHES = {
            "default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": "redis://x"}
        }
        apps.get_app_config("ingreso_directorio").ready()

    @pytest.mark.parametrize(
        "backend",
        [
            "django.core.cache.backends.locmem.LocMemCache",
            "django.core.cache.backends.dummy.DummyCache",
            "django.core.cache.backends.filebased.FileBasedCache",
            "django.core.cache.backends.db.DatabaseCache",
        ],
    )
    def test_una_cache_no_compartida_no_arranca(self, settings, tmp_path, backend):
        # Regresión (árbitro, ronda 1): con LocMem y 4 workers pasaban 12 binds; con Dummy, todos.
        self.test_habilitado_y_bien_configurado_arranca(settings, tmp_path)
        settings.CACHES = {"default": {"BACKEND": backend}}
        with pytest.raises(ImproperlyConfigured, match="no es compartida"):
            apps.get_app_config("ingreso_directorio").ready()

    def test_configuracion_y_cache_se_informan_juntas(self, settings):
        settings.INGRESO_DIRECTORIO = {**settings.INGRESO_DIRECTORIO, "HABILITADO": True}
        with pytest.raises(ImproperlyConfigured) as error:
            apps.get_app_config("ingreso_directorio").ready()
        assert "DIRECTORIO_SERVIDORES está vacío" in str(error.value) and "no es compartida" in str(error.value)

    def test_un_alias_de_cache_inexistente_no_arranca(self, settings, tmp_path):
        self.test_habilitado_y_bien_configurado_arranca(settings, tmp_path)
        settings.INGRESO_DIRECTORIO = {**settings.INGRESO_DIRECTORIO, "CACHE": "tope"}
        with pytest.raises(ImproperlyConfigured, match="no hay una caché «tope»"):
            apps.get_app_config("ingreso_directorio").ready()


class TestSecretos:
    def test_la_clave_de_servicio_queda_oculta_en_los_informes_de_error(self, settings):
        # Regresión (árbitro, ronda 1): con la clave "CLAVE_SERVICIO" Django la mostraba en claro.
        from django.views.debug import SafeExceptionReporterFilter

        settings.INGRESO_DIRECTORIO = ajustes.ajustes_desde_entorno({"DIRECTORIO_CLAVE_SERVICIO": "no-debe-verse"})
        seguros = SafeExceptionReporterFilter().get_safe_settings()
        assert "no-debe-verse" not in str(seguros["INGRESO_DIRECTORIO"])

    def test_la_clave_no_se_recorta(self):
        assert leer_entorno({"DIRECTORIO_CLAVE_SERVICIO": " con espacios "})["PASSWORD_SERVICIO"] == " con espacios "

    def test_una_variable_vacia_usa_el_valor_por_defecto(self):
        valores = leer_entorno({"DIRECTORIO_CUENTAS_LOCALES": "", "DIRECTORIO_MAX_FALLOS_POR_CUENTA": "  "})
        assert valores["CUENTAS_LOCALES"] is True and valores["MAX_FALLOS_POR_CUENTA"] == 3

    def test_variables_mal_escritas(self):
        entorno = {"DIRECTORIO_FALLOS_OTRAS_APPS": "2", "DIRECTORIO_HABILITADO": "true", "OTRA": "x"}
        assert variables_desconocidas(entorno) == ["DIRECTORIO_FALLOS_OTRAS_APPS"]

    def test_las_claves_del_mapa_son_las_que_usa_desde_mapa(self, tmp_path):
        # Antes esta comprobación vivía en las pruebas de Samba y se saltaba sin AD.
        ca = tmp_path / "ca.pem"
        ca.write_text("-")
        valores = {
            **leer_entorno({}),
            "SERVIDORES": ("ldaps://dc1",),
            "CA_ARCHIVO": str(ca),
            "USUARIO_SERVICIO": "u",
            "PASSWORD_SERVICIO": "p",
            "BASE_BUSQUEDA": "b",
            "GRUPO_DN": "g",
        }
        assert ConfigDirectorio.desde_mapa(valores).clave_servicio == "p"


class TestUsuarioParaAxes:
    def test_normaliza_las_variantes(self):
        for texto in ("Fernanda", "MAIPU\\fernanda", " fernanda "):
            assert usuario_para_axes(None, {"username": texto}) == "fernanda"

    def test_lee_el_post_si_no_vienen_credenciales(self):
        request = RequestFactory().post("/", {"username": "MAIPU\\Fernanda"})
        assert usuario_para_axes(request, None) == "fernanda"

    def test_un_texto_ilegible_se_cuenta_tal_cual(self):
        assert usuario_para_axes(None, {"username": "a@b@c"}) == "a@b@c"
        assert usuario_para_axes(None, {}) == ""
