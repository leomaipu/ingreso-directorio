"""Lectura de DIRECTORIO_* (config.leer_entorno) y ajustes de Django (django/ajustes.py, apps.py)."""

import pytest
from django.apps import apps
from django.core.exceptions import ImproperlyConfigured
from django.test import RequestFactory

from ingreso_directorio.config import ConfigDirectorio, leer_entorno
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
            "CLAVE_SERVICIO": "x",
            "BASE_BUSQUEDA": "DC=maipu,DC=test",
            "GRUPO_DN": "CN=g,DC=maipu,DC=test",
        }
        apps.get_app_config("ingreso_directorio").ready()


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
