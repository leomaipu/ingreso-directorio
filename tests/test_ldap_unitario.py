"""
Partes del adaptador LDAP que se prueban sin un directorio real: el filtro de búsqueda, la lectura
de los rechazos de AD y que nada de ldap3 filtre la clave. Contra un AD real (Samba), ver
test_integracion_samba.py.
"""

import re
import socket
import struct

import pytest
from ldap3.core.exceptions import LDAPSocketOpenError, LDAPSocketReceiveError

from ingreso_directorio.adaptadores.ldap import (
    AtributoIlegible,
    DirectorioLdap,
    _ConexionLdap,
    _entero,
    _segundos,
    filtro_busqueda,
    resultado_de_rechazo,
)
from ingreso_directorio.config import ConfigDirectorio
from ingreso_directorio.dominio import DirectorioNoDisponible, FormaUsuario, ResultadoClave, UsuarioIngresado

GRUPO = "CN=Reservas-Panel,CN=Users,DC=maipu,DC=test"


def config(tmp_path, **cambios):
    ca = tmp_path / "ca.pem"
    ca.write_text("x")
    valores = {
        "SERVIDORES": ["ldaps://dc1.maipu.test"],
        "CA_ARCHIVO": str(ca),
        "USUARIO_SERVICIO": "svc-reservas@maipu.test",
        "PASSWORD_SERVICIO": "Clave-De-Servicio-Secreta",
        "BASE_BUSQUEDA": "DC=maipu,DC=test",
        "GRUPO_DN": GRUPO,
        "TIMEOUT_SEGUNDOS": 1.0,
    }
    valores.update(cambios)
    return ConfigDirectorio.desde_mapa(valores)


class TestFiltro:
    def test_busca_por_cuenta_en_el_grupo_anidado_y_solo_habilitadas(self, tmp_path):
        filtro = filtro_busqueda(config(tmp_path), UsuarioIngresado(FormaUsuario.CUENTA, "fernanda"))
        assert filtro == (
            "(&(objectCategory=person)(objectClass=user)(sAMAccountName=fernanda)"
            f"(memberOf:1.2.840.113556.1.4.1941:={GRUPO})"
            "(!(userAccountControl:1.2.840.113556.1.4.803:=2)))"
        )

    def test_upn_usa_su_atributo(self, tmp_path):
        filtro = filtro_busqueda(config(tmp_path), UsuarioIngresado(FormaUsuario.UPN, "f@maipu.test"))
        assert "(userPrincipalName=f@maipu.test)" in filtro

    def test_sin_grupos_anidados(self, tmp_path):
        filtro = filtro_busqueda(config(tmp_path, GRUPOS_ANIDADOS=False), UsuarioIngresado(FormaUsuario.CUENTA, "f"))
        assert f"(memberOf={GRUPO})" in filtro and "1.2.840.113556.1.4.1941" not in filtro

    @pytest.mark.parametrize("ataque", ["*", "admin)(|(objectClass=*", "x)(memberOf=*", "\\2a", "a\x00b"])
    def test_lo_ingresado_se_escapa(self, tmp_path, ataque):
        # Inyección de filtro LDAP: ningún carácter especial puede llegar sin escapar.
        filtro = filtro_busqueda(config(tmp_path), UsuarioIngresado(FormaUsuario.CUENTA, ataque))
        valor = filtro.split("(sAMAccountName=", 1)[1].split(")(memberOf", 1)[0]
        # Solo caracteres comunes o secuencias de escape \XX (RFC 4515).
        assert re.fullmatch(r"(?:[^\\*()\x00]|\\[0-9a-f]{2})*", valor), valor
        assert filtro.count("(") == filtro.count(")")

    def test_el_dn_del_grupo_se_escapa(self, tmp_path):
        filtro = filtro_busqueda(
            config(tmp_path, GRUPO_DN="CN=Grupo (Reservas)*,DC=maipu,DC=test"),
            UsuarioIngresado(FormaUsuario.CUENTA, "f"),
        )
        assert "CN=Grupo \\28Reservas\\29\\2a,DC=maipu,DC=test" in filtro


@pytest.mark.parametrize(
    ("mensaje", "resultado"),
    [
        (
            "80090308: LdapErr: DSID-0C0903A9, comment: AcceptSecurityContext error, data 52e, v1db1",
            ResultadoClave.INCORRECTA,
        ),
        ("... data 533, v1db1", ResultadoClave.CUENTA_DESHABILITADA),
        ("... data 532, v4563", ResultadoClave.CLAVE_VENCIDA),
        ("... data 773, v4563", ResultadoClave.DEBE_CAMBIAR_CLAVE),
        ("... data 775, v4563", ResultadoClave.CUENTA_BLOQUEADA),
        ("... data 701, v4563", ResultadoClave.CUENTA_VENCIDA),
        ("... DATA 52E, v4563", ResultadoClave.INCORRECTA),
        ("... data 999, v4563", ResultadoClave.RECHAZADA),
        ("", ResultadoClave.RECHAZADA),
        (None, ResultadoClave.RECHAZADA),
    ],
)
def test_rechazos_de_ad(mensaje, resultado):
    assert resultado_de_rechazo(mensaje) is resultado


class TestNadaFiltraLaClave:
    def test_repr_de_la_conexion(self, tmp_path):
        directorio = DirectorioLdap(config(tmp_path))
        conexion = _ConexionLdap(directorio._servidores[0], user="u", password="Clave-Del-Funcionario")
        assert "Clave-Del-Funcionario" not in repr(conexion)
        assert "Clave-Del-Funcionario" not in str(conexion)

    def test_repr_del_directorio(self, tmp_path):
        assert "Clave-De-Servicio-Secreta" not in repr(DirectorioLdap(config(tmp_path)))


def _puerto_cerrado():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.parametrize("espera", [0.5, 2.5, 5.0])
def test_la_espera_decimal_llega_a_ldap3_como_entero(tmp_path, monkeypatch, espera):
    # Regresión: ldap3 hace struct.pack("LL", espera, 0). Con 5.0, el valor por defecto, ningún ingreso funcionaba.
    usadas = []

    def bind(conexion):
        usadas.append(struct.pack("LL", conexion.receive_timeout, 0))
        raise LDAPSocketOpenError("sin red")

    monkeypatch.setattr(_ConexionLdap, "bind", bind)
    with pytest.raises(DirectorioNoDisponible, match="LDAPSocketOpenError"):
        DirectorioLdap(config(tmp_path, TIMEOUT_SEGUNDOS=espera)).politicas_bloqueo()
    assert usadas == [struct.pack("LL", int(-(-espera // 1)), 0)]


class EntradaFalsa:
    """Imita una entrada de ldap3 cuyos atributos no se pudieron leer (vienen vacíos)."""

    def __init__(self, **valores):
        self._valores = valores

    def __getitem__(self, atributo):
        return type("Atributo", (), {"raw_values": self._valores.get(atributo, [])})()


class TestAtributosDePolitica:
    def test_un_atributo_ilegible_es_un_error_nunca_cero(self):
        # Regresión (árbitro, ronda 3): un umbral ilegible se leía como 0 = "no bloquea".
        with pytest.raises(AtributoIlegible, match="msDS-LockoutThreshold ilegible en PSO X"):
            _entero(EntradaFalsa(), "msDS-LockoutThreshold", "PSO X")

    def test_valores_legibles(self):
        entrada = EntradaFalsa(umbral=[b"3"], ventana=[b"-27000000000"])
        assert _entero(entrada, "umbral", "dominio") == 3
        assert _segundos(entrada, "ventana", "dominio") == 45 * 60


class TestSinFailoverTrasEnviarLaClave:
    """Si el bind del funcionario pudo llegar al controlador (falla de recepción), no se repite la clave
    en otro controlador: el AD contaría dos fallos (árbitro, ronda 3). Si no se pudo ni conectar, sí."""

    def _directorio_con_binds(self, tmp_path, monkeypatch, error):
        directorio = DirectorioLdap(config(tmp_path, SERVIDORES=["ldaps://dc1.maipu.test", "ldaps://dc2.maipu.test"]))
        intentos = []

        def bind_falso(conexion):
            intentos.append(conexion.server.host)
            raise error

        monkeypatch.setattr(_ConexionLdap, "bind", bind_falso)
        return directorio, intentos

    def test_falla_de_recepcion_no_pasa_al_siguiente(self, tmp_path, monkeypatch):
        directorio, intentos = self._directorio_con_binds(tmp_path, monkeypatch, LDAPSocketReceiveError("timeout"))
        cuenta = type("C", (), {"dn": "CN=x", "usuario": "x"})()
        with pytest.raises(DirectorioNoDisponible):
            directorio.verificar_clave(cuenta, "una-clave")
        assert intentos == ["dc1.maipu.test"]

    def test_sin_conexion_si_pasa_al_siguiente(self, tmp_path, monkeypatch):
        directorio, intentos = self._directorio_con_binds(tmp_path, monkeypatch, LDAPSocketOpenError("rechazada"))
        cuenta = type("C", (), {"dn": "CN=x", "usuario": "x"})()
        with pytest.raises(DirectorioNoDisponible):
            directorio.verificar_clave(cuenta, "una-clave")
        assert intentos == ["dc1.maipu.test", "dc2.maipu.test"]

    def test_la_cuenta_de_servicio_si_hace_failover(self, tmp_path, monkeypatch):
        directorio, intentos = self._directorio_con_binds(tmp_path, monkeypatch, LDAPSocketReceiveError("timeout"))
        with pytest.raises(DirectorioNoDisponible):
            directorio.buscar(UsuarioIngresado(FormaUsuario.CUENTA, "x"))
        assert intentos == ["dc1.maipu.test", "dc2.maipu.test"]


class TestServidoresCaidos:
    def test_sin_servidores_que_respondan_lanza_no_disponible_sin_encadenar(self, tmp_path):
        servidores = [f"ldaps://127.0.0.1:{_puerto_cerrado()}", f"ldaps://localhost:{_puerto_cerrado()}"]
        directorio = DirectorioLdap(config(tmp_path, SERVIDORES=servidores))
        with pytest.raises(DirectorioNoDisponible) as error:
            directorio.buscar(UsuarioIngresado(FormaUsuario.CUENTA, "fernanda"))
        # Sin excepción original encadenada: su traceback pasaría por ldap3, donde la clave es una
        # variable local, y GlitchTip la recibiría.
        assert error.value.__cause__ is None and error.value.__context__ is None
        assert "Clave-De-Servicio-Secreta" not in str(error.value)
        # Probó los dos servidores, y el mensaje dice por qué falló cada uno.
        mensaje = str(error.value)
        assert "127.0.0.1: LDAPSocketOpenError" in mensaje and "localhost: LDAPSocketOpenError" in mensaje

    def test_verificar_clave_vacia_no_contacta_al_directorio(self, tmp_path):
        directorio = DirectorioLdap(config(tmp_path, SERVIDORES=[f"ldaps://127.0.0.1:{_puerto_cerrado()}"]))
        cuenta = type("C", (), {"dn": "CN=x", "usuario": "x"})()
        # Si intentara conectarse lanzaría DirectorioNoDisponible.
        assert directorio.verificar_clave(cuenta, "") is ResultadoClave.INCORRECTA
