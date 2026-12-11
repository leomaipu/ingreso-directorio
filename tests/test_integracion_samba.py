"""
Pruebas contra un Active Directory REAL: el Samba AD DC de pruebas/samba-ad/ (dominio
MAIPU.TEST, usuarios de semilla.sh). Se saltan si no está configurado; para correrlas, ver
pruebas/samba-ad/README.md:

    DIRECTORIO_PRUEBAS_SERVIDOR=ldaps://dc1.maipu.test
    DIRECTORIO_PRUEBAS_CA=/ruta/ca-pruebas.pem
"""

import contextlib
import os
import socket
import ssl
import threading
import time
from io import StringIO

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from ldap3 import NONE, Connection, Server, Tls
from ldap3.protocol.formatters.formatters import format_uuid_le

from ingreso_directorio.adaptadores.ldap import DirectorioLdap
from ingreso_directorio.config import ConfigDirectorio, leer_entorno
from ingreso_directorio.django.cuentas import CuentasDjango
from ingreso_directorio.dominio import (
    DirectorioNoDisponible,
    FormaUsuario,
    IngresoBloqueado,
    PoliticaBloqueo,
    ResultadoClave,
    UsuarioIngresado,
)
from ingreso_directorio.ingreso import IngresoPorDirectorio
from ingreso_directorio.limitador import LimitadorDeFallos

from fabricas import usuario_con_perfil

SERVIDOR = os.environ.get("DIRECTORIO_PRUEBAS_SERVIDOR", "")
CA = os.environ.get("DIRECTORIO_PRUEBAS_CA", "")
CLAVE = os.environ.get("DIRECTORIO_PRUEBAS_CLAVE", "Clave-Prueba-2026!")
SERVICIO = os.environ.get("DIRECTORIO_PRUEBAS_SERVICIO", "svc-reservas@maipu.test")
CLAVE_SERVICIO = os.environ.get("DIRECTORIO_PRUEBAS_CLAVE_SERVICIO", "Servicio-Prueba-2026!")
BASE = "DC=maipu,DC=test"

pytestmark = pytest.mark.skipif(not (SERVIDOR and CA), reason="sin AD de pruebas (DIRECTORIO_PRUEBAS_*)")


def valores(**cambios):
    datos = {
        "HABILITADO": True,
        "SERVIDORES": [SERVIDOR],
        "CA_ARCHIVO": CA,
        "USUARIO_SERVICIO": SERVICIO,
        "CLAVE_SERVICIO": CLAVE_SERVICIO,
        "BASE_BUSQUEDA": BASE,
        "GRUPO_DN": f"CN=Reservas-Panel,CN=Users,{BASE}",
        "GRUPOS_ANIDADOS": True,
        "ATRIBUTO_CUENTA": "sAMAccountName",
        "ATRIBUTO_UPN": "userPrincipalName",
        "TIMEOUT_SEGUNDOS": 3,
        "MAX_FALLOS_POR_CUENTA": 3,
        "VENTANA_FALLOS_MINUTOS": 35,
        "FALLOS_OTRAS_APLICACIONES": 0,
        "PSO_REVISADAS": True,
        "CUENTAS_LOCALES": True,
    }
    datos.update(cambios)
    return datos


def directorio(**cambios):
    return DirectorioLdap(ConfigDirectorio.desde_mapa(valores(**cambios)))


def ingreso(**cambios):
    return IngresoPorDirectorio(directorio(**cambios), LimitadorDeFallos(cache, 3, 60), CuentasDjango())


class SinCuentasLocales:
    """Puerto Cuentas mínimo: nadie es local y el usuario es la cuenta misma (sin base de datos)."""

    def es_local(self, nombre):
        return False

    def usuario_para(self, cuenta):
        return cuenta


def cuenta_de(texto):
    return directorio().buscar(UsuarioIngresado.desde_texto(texto))


class TestBusqueda:
    def test_miembro_directo(self):
        cuenta = cuenta_de("fernanda.delvalle")
        assert cuenta.usuario == "fernanda.delvalle"
        assert (cuenta.nombre, cuenta.apellido, cuenta.correo) == (
            "Fernanda",
            "Del Valle",
            "fernanda.delvalle@maipu.test",
        )

    def test_miembro_por_grupo_anidado(self):
        assert cuenta_de("anidado").usuario == "anidado"

    def test_sin_grupos_anidados_el_miembro_indirecto_no_entra(self):
        assert directorio(GRUPOS_ANIDADOS=False).buscar(UsuarioIngresado.desde_texto("anidado")) is None

    def test_upn_y_netbios_llevan_a_la_cuenta_canonica(self):
        assert cuenta_de("Juan.Perez@maipu.test").usuario == "jperez"
        assert cuenta_de("MAIPU\\JPerez").usuario == "jperez"

    @pytest.mark.parametrize("texto", ["fuera", "deshabilitado", "no.existe"])
    def test_sin_acceso(self, texto):
        assert cuenta_de(texto) is None

    @pytest.mark.parametrize("ataque", ["*", "fernanda*", "*)(sAMAccountName=*", "admin)(|(objectClass=*"])
    def test_inyeccion_de_filtro(self, ataque):
        assert directorio().buscar(UsuarioIngresado(FormaUsuario.CUENTA, ataque)) is None


class TestClave:
    def test_correcta_e_incorrecta(self):
        cuenta = cuenta_de("fernanda.delvalle")
        assert directorio().verificar_clave(cuenta, CLAVE) is ResultadoClave.CORRECTA
        assert directorio().verificar_clave(cuenta, CLAVE + "x") is ResultadoClave.INCORRECTA

    def test_debe_cambiar_la_clave(self):
        cuenta = cuenta_de("cambiar.clave")
        assert directorio().verificar_clave(cuenta, CLAVE) is ResultadoClave.DEBE_CAMBIAR_CLAVE


@pytest.mark.django_db
class TestIngresoCompleto:
    def test_crea_el_usuario_de_django(self):
        usuario = ingreso().autenticar("MAIPU\\Fernanda.DelValle", CLAVE)
        assert usuario.username == "fernanda.delvalle" and not usuario.has_usable_password()
        # El vínculo guarda el objectGUID real, en la forma canónica de AD. Se compara con el valor que
        # formatea ldap3 por su cuenta (no con nuestro propio código, que sería tautológico).
        with _conexion(SERVICIO, CLAVE_SERVICIO) as conexion:
            conexion.search(BASE, "(sAMAccountName=fernanda.delvalle)", attributes=["objectGUID"])
            crudo = conexion.entries[0]["objectGUID"].raw_values[0]
        guid_ldap3 = format_uuid_le(crudo).strip("{}").lower()
        assert usuario.vinculo_directorio.guid == guid_ldap3

    def test_un_nombre_reutilizado_en_el_ad_no_hereda_el_usuario(self):
        # Regresión (árbitro, ronda 2): si se borra la cuenta del AD y se crea otra con el mismo
        # nombre, su objectGUID es otro. Se simula cambiando el GUID guardado.
        usuario = ingreso().autenticar("fernanda.delvalle", CLAVE)
        usuario.vinculo_directorio.guid = "00000000-0000-0000-0000-000000000000"
        usuario.vinculo_directorio.save()
        assert ingreso().autenticar("fernanda.delvalle", CLAVE) is None

    def test_por_http(self, client, settings):
        settings.INGRESO_DIRECTORIO = valores()
        settings.AUTHENTICATION_BACKENDS = [
            "axes.backends.AxesStandaloneBackend",
            "ingreso_directorio.django.backend.DirectorioBackend",
        ]
        respuesta = client.post(reverse("ingresar"), {"username": "anidado", "password": CLAVE})
        assert respuesta.status_code == 302 and respuesta.url == reverse("inicio")

    def test_no_bloquea_la_cuenta_de_windows(self):
        """
        El AD de pruebas bloquea tras 5 claves erróneas (semilla.sh); la app corta a las 3. Tras
        muchos intentos fallidos por la app, la cuenta en el AD NO queda bloqueada y su contador
        de fallos queda en 3.
        """
        entrada = ingreso()
        intentos_enviados = 0
        for _ in range(8):
            try:
                entrada.autenticar("bloqueable", "Clave-Equivocada-1")
                intentos_enviados += 1
            except IngresoBloqueado:
                pass
        assert intentos_enviados == 3
        assert _atributo_ad("bloqueable", "badPwdCount") == 3
        assert _atributo_ad("bloqueable", "lockoutTime") == 0
        # Pasada la ventana (acá: caché limpia), el funcionario entra con su clave de siempre, y
        # eso deja el contador del AD en cero para la próxima corrida.
        cache.clear()
        assert ingreso().autenticar("bloqueable", CLAVE) is not None
        assert _atributo_ad("bloqueable", "badPwdCount") == 0

    def test_ingresos_simultaneos_no_bloquean_la_cuenta_de_windows(self):
        """
        Regresión (árbitro, ALTA 1): 12 ingresos simultáneos con clave errónea. Antes llegaban los 12
        al AD y la cuenta quedaba bloqueada; con la reserva atómica llegan solo 3.
        """
        entrada = IngresoPorDirectorio(directorio(), LimitadorDeFallos(cache, 3, 60), SinCuentasLocales())
        barrera = threading.Barrier(12)

        def intentar():
            barrera.wait()
            with contextlib.suppress(IngresoBloqueado):
                entrada.autenticar("concurrente", "Clave-Equivocada-2")

        hilos = [threading.Thread(target=intentar) for _ in range(12)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join()
        assert _atributo_ad("concurrente", "badPwdCount") == 3
        assert _atributo_ad("concurrente", "lockoutTime") == 0
        cache.clear()
        assert entrada.autenticar("concurrente", CLAVE) is not None  # deja el contador en cero
        assert _atributo_ad("concurrente", "badPwdCount") == 0

    def test_una_cuenta_local_homonima_no_manda_su_clave_al_ad(self, client, settings):
        """Regresión (árbitro, MEDIA 4), con el AD real: admin.local existe en el AD y como cuenta
        LOCAL de Django; sus ingresos locales no suman fallos a la cuenta del AD."""
        settings.INGRESO_DIRECTORIO = valores()
        settings.AUTHENTICATION_BACKENDS = [
            "axes.backends.AxesStandaloneBackend",
            "ingreso_directorio.django.backend.DirectorioBackend",
            "django.contrib.auth.backends.ModelBackend",
        ]
        usuario_con_perfil("admin.local", password="clave-local-de-emergencia")
        for numero in range(5):
            respuesta = client.post(
                reverse("ingresar"),
                {"username": "admin.local", "password": "clave-local-de-emergencia"},
                REMOTE_ADDR=f"10.9.0.{numero}",
            )
            assert respuesta.status_code == 302
            client.logout()
        assert _atributo_ad("admin.local", "badPwdCount") == 0


ADMIN = os.environ.get("DIRECTORIO_PRUEBAS_ADMIN", "Administrator@maipu.test")
CLAVE_ADMIN = os.environ.get("DIRECTORIO_PRUEBAS_CLAVE_ADMIN", "Admin-Prueba-2026!")
PSO_DN = f"CN=PSO-Pruebas,CN=Password Settings Container,CN=System,{BASE}"


@pytest.fixture
def pso_estricta():
    """Una política granular (PSO) que aplica 3 intentos y 45 min al grupo de acceso: más estricta
    que la del dominio (5 y 30). La crea y la borra el administrador del AD de pruebas."""
    with _conexion(ADMIN, CLAVE_ADMIN) as admin:
        admin.delete(PSO_DN)  # por si quedó de una corrida interrumpida
        ventana = str(-45 * 60 * 10_000_000)  # 100 ns, en negativo (convención de AD)
        assert admin.add(
            PSO_DN,
            "msDS-PasswordSettings",
            {
                "msDS-PasswordSettingsPrecedence": "10",
                "msDS-PasswordReversibleEncryptionEnabled": "FALSE",
                "msDS-PasswordHistoryLength": "0",
                "msDS-PasswordComplexityEnabled": "FALSE",
                "msDS-MinimumPasswordLength": "0",
                "msDS-MinimumPasswordAge": "0",
                "msDS-MaximumPasswordAge": "-9223372036854775808",
                "msDS-LockoutThreshold": "3",
                "msDS-LockoutObservationWindow": ventana,
                "msDS-LockoutDuration": ventana,
                "msDS-PSOAppliesTo": f"CN=Reservas-Panel,CN=Users,{BASE}",
            },
        ), admin.result
    yield
    with _conexion(ADMIN, CLAVE_ADMIN) as admin:
        admin.delete(PSO_DN)


class TestDiagnostico:
    def test_lee_la_politica_de_bloqueo_del_ad(self):
        # semilla.sh: umbral 5, olvida los fallos a los 30 minutos.
        assert directorio().politicas_bloqueo() == [PoliticaBloqueo(umbral=5, ventana_segundos=30 * 60)]

    def test_comando_con_la_configuracion_correcta(self, settings):
        settings.INGRESO_DIRECTORIO = valores()
        salida = StringIO()
        call_command("probar_directorio", "anidado", stdout=salida)
        assert "anidado habilitada y en el grupo de acceso" in salida.getvalue()
        assert "Ingreso por directorio: OK" in salida.getvalue()

    def test_sin_confirmar_las_pso_no_da_el_ok(self, settings, pso_estricta):
        # Como en un AD real, la cuenta de servicio no ve la PSO: lo visible no prueba que no haya
        # más, así que sin la confirmación de Operaciones el diagnóstico falla (árbitro, ronda 3).
        settings.INGRESO_DIRECTORIO = valores(PSO_REVISADAS=False)
        with pytest.raises(CommandError, match="DIRECTORIO_PSO_REVISADAS"):
            call_command("probar_directorio", stdout=StringIO())

    def test_con_permiso_para_ver_las_pso_detecta_la_mas_estricta(self, settings, pso_estricta):
        # Regresión (árbitro, ronda 2): con una PSO de 3 intentos, el tope de 3 bloquea la cuenta. Con
        # una cuenta que puede ver las PSO (acá, el administrador del AD de pruebas), el comando lo detecta.
        settings.INGRESO_DIRECTORIO = valores(USUARIO_SERVICIO=ADMIN, CLAVE_SERVICIO=CLAVE_ADMIN)
        politicas = directorio(USUARIO_SERVICIO=ADMIN, CLAVE_SERVICIO=CLAVE_ADMIN).politicas_bloqueo()
        assert PoliticaBloqueo(umbral=3, ventana_segundos=45 * 60, origen="PSO PSO-Pruebas") in politicas
        with pytest.raises(CommandError, match="PSO PSO-Pruebas"):
            call_command("probar_directorio", stdout=StringIO())

    def test_comando_detecta_una_ventana_mas_corta_que_la_del_ad(self, settings):
        settings.INGRESO_DIRECTORIO = valores(VENTANA_FALLOS_MINUTOS=10)
        with pytest.raises(CommandError, match="VENTANA"):
            call_command("probar_directorio", stdout=StringIO())

    def test_comando_detecta_un_tope_que_alcanza_el_umbral(self, settings):
        settings.INGRESO_DIRECTORIO = valores(MAX_FALLOS_POR_CUENTA=5)
        with pytest.raises(CommandError, match="umbral"):
            call_command("probar_directorio", stdout=StringIO())


class TestFallasDeConexion:
    def test_ca_equivocada(self):
        otra_ca = "/etc/ssl/certs/ca-certificates.crt"  # CA públicas: no firman al AD de pruebas
        with pytest.raises(DirectorioNoDisponible):
            directorio(CA_ARCHIVO=otra_ca).buscar(UsuarioIngresado.desde_texto("fernanda.delvalle"))

    def test_nombre_del_servidor_que_no_calza_con_el_certificado(self):
        host = SERVIDOR.split("://", 1)[1].split(":")[0]
        por_ip = f"ldaps://{socket.gethostbyname(host)}"
        with pytest.raises(DirectorioNoDisponible):
            directorio(SERVIDORES=[por_ip]).buscar(UsuarioIngresado.desde_texto("fernanda.delvalle"))

    def test_clave_de_servicio_equivocada(self):
        with pytest.raises(DirectorioNoDisponible, match="cuenta de servicio"):
            directorio(CLAVE_SERVICIO="otra").buscar(UsuarioIngresado.desde_texto("fernanda.delvalle"))

    def test_si_el_primer_controlador_no_responde_usa_el_segundo(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            cerrado = f"ldaps://127.0.0.1:{s.getsockname()[1]}"
        assert directorio(SERVIDORES=[cerrado, SERVIDOR]).buscar(UsuarioIngresado.desde_texto("anidado")) is not None

    def test_un_controlador_que_no_contesta_respeta_el_timeout(self):
        # 10.255.255.1: dirección privada sin nadie detrás; el SYN no recibe respuesta.
        inicio = time.monotonic()
        with pytest.raises(DirectorioNoDisponible):
            directorio(SERVIDORES=["ldaps://10.255.255.1"], TIMEOUT_SEGUNDOS=1).buscar(
                UsuarioIngresado.desde_texto("anidado")
            )
        assert time.monotonic() - inicio < 5


def _conexion(usuario, clave):
    servidor = Server(SERVIDOR, use_ssl=True, get_info=NONE, tls=Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=CA))
    return Connection(servidor, user=usuario, password=clave, auto_bind=True)


def _atributo_ad(cuenta, atributo):
    """Valor numérico crudo de un atributo de la cuenta en el AD (0 si no lo tiene)."""
    with _conexion(SERVICIO, CLAVE_SERVICIO) as conexion:
        conexion.search(BASE, f"(sAMAccountName={cuenta})", attributes=[atributo])
        crudo = conexion.entries[0][atributo].raw_values
        return int(crudo[0]) if crudo else 0


def test_la_configuracion_de_las_pruebas_es_la_de_settings():
    # Las claves de valores() deben ser exactamente las de leer_entorno(): si se agrega una variable
    # nueva, estas pruebas la tienen que conocer.
    assert set(valores()) == set(leer_entorno({}))
