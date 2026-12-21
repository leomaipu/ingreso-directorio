"""
Adaptador LDAP (ldap3) de los puertos dominio.Directorio y dominio.FuentePoliticas, para Active
Directory (también Samba AD).

Es el ÚNICO módulo de la librería que importa ldap3: cambiar de biblioteca LDAP, o agregar otro
tipo de directorio, es escribir otro adaptador como este sin tocar el caso de uso. Reglas que cumple:

- Solo LDAPS, validando el certificado contra DIRECTORIO_CA_ARCHIVO y el nombre del servidor.
- Varios servidores (controladores de dominio): si uno no responde, prueba el siguiente.
- Nunca deja escapar una excepción de ldap3, ni siquiera encadenada: el objeto de conexión de
  ldap3 muestra la clave en su repr, y dentro de bind() la petición con la clave en claro es una
  variable local. Un traceback que pase por ahí llegaría completo a GlitchTip. Toda falla se
  traduce a DirectorioNoDisponible, lanzada FUERA del bloque except (sin __context__).
- No revisa revocación (CRL/OCSP) de los certificados: confía en la CA configurada.
- Nunca registra la clave ni el resultado crudo del bind.
"""

import contextlib
import logging
import math
import re
import ssl
import uuid

from ldap3 import BASE, LEVEL, NONE, SIMPLE, Connection, Server, Tls
from ldap3.core.exceptions import (
    LDAPException,
    LDAPSocketOpenError,
    LDAPSocketReceiveError,
    LDAPSocketSendError,
)
from ldap3.utils.conv import escape_filter_chars

from ..config import ConfigDirectorio
from ..dominio import (
    CuentaDirectorio,
    DirectorioNoDisponible,
    FormaUsuario,
    PoliticaBloqueo,
    ResultadoClave,
)

logger = logging.getLogger("ingreso_directorio")

# Regla de coincidencia de AD que sigue la pertenencia a grupos de forma recursiva
# (LDAP_MATCHING_RULE_IN_CHAIN): incluye a quien está en un grupo que está en el grupo de acceso.
_EN_CADENA = "1.2.840.113556.1.4.1941"
# Bit ACCOUNTDISABLE de userAccountControl, comparado con LDAP_MATCHING_RULE_BIT_AND.
_CUENTA_DESHABILITADA = "(userAccountControl:1.2.840.113556.1.4.803:=2)"

# AD explica un invalidCredentials con un subcódigo en el mensaje: "... data 52e, v4563".
_SUBCODIGO_AD = re.compile(r"\bdata ([0-9a-f]{3})\b", re.I)
_RESULTADO_POR_SUBCODIGO = {
    "52e": ResultadoClave.INCORRECTA,
    "525": ResultadoClave.RECHAZADA,  # la cuenta ya no existe
    "530": ResultadoClave.RECHAZADA,  # fuera del horario permitido
    "531": ResultadoClave.RECHAZADA,  # equipo no permitido
    "532": ResultadoClave.CLAVE_VENCIDA,
    "533": ResultadoClave.CUENTA_DESHABILITADA,
    "701": ResultadoClave.CUENTA_VENCIDA,
    "773": ResultadoClave.DEBE_CAMBIAR_CLAVE,
    "775": ResultadoClave.CUENTA_BLOQUEADA,
}
_ATRIBUTOS = ("givenName", "sn", "mail")


class _ConexionLdap(Connection):
    """Conexión de ldap3 cuyo repr NO incluye la clave (el de ldap3 sí la incluye)."""

    def __repr__(self):
        return f"<ConexionLdap {getattr(self.server, 'host', '?')}>"

    __str__ = __repr__


def filtro_busqueda(config, usuario):
    """Filtro LDAP que encuentra la cuenta SOLO si existe, está habilitada y pertenece al grupo de
    acceso. Lo que escribió el funcionario y el DN del grupo se escapan (RFC 4515)."""
    atributo = config.atributo_cuenta if usuario.forma is FormaUsuario.CUENTA else config.atributo_upn
    valor = escape_filter_chars(usuario.valor)
    grupo = escape_filter_chars(config.grupo_dn)
    pertenencia = f"(memberOf:{_EN_CADENA}:={grupo})" if config.grupos_anidados else f"(memberOf={grupo})"
    return f"(&(objectCategory=person)(objectClass=user)({atributo}={valor}){pertenencia}(!{_CUENTA_DESHABILITADA}))"


def resultado_de_rechazo(mensaje):
    """Traduce el mensaje de un invalidCredentials de AD a un ResultadoClave."""
    coincidencia = _SUBCODIGO_AD.search(mensaje or "")
    if coincidencia is None:
        return ResultadoClave.RECHAZADA
    return _RESULTADO_POR_SUBCODIGO.get(coincidencia.group(1).lower(), ResultadoClave.RECHAZADA)


class DirectorioLdap:
    def __init__(self, config: ConfigDirectorio):
        self._config = config
        tls = Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=config.ca_archivo)
        self._servidores = [
            Server(url, use_ssl=True, tls=tls, get_info=NONE, connect_timeout=config.timeout_segundos)
            for url in config.servidores
        ]

    def __repr__(self):
        return f"<DirectorioLdap {', '.join(self._config.servidores)}>"

    def _bind(self, usuario, clave, solo_si_no_se_envio=False):
        """
        Abre una conexión y hace el bind, probando los servidores en orden. Devuelve
        (conexion_o_None, mensaje): la conexión si el bind fue aceptado; None y el mensaje del
        servidor si rechazó las credenciales. Lanza DirectorioNoDisponible si ninguno respondió.

        Con `solo_si_no_se_envio` (bind con la clave de un funcionario), pasa al siguiente
        controlador solo si no se pudo abrir la conexión (TLS incluido), nunca tras un error que
        pudo ocurrir con el bind ya enviado.
        """
        fallas = []
        for servidor in self._servidores:
            conexion = _ConexionLdap(
                servidor,
                user=usuario,
                password=clave,
                authentication=SIMPLE,
                # ldap3 lo entrega al sistema como entero: con un decimal falla antes de enviar nada
                receive_timeout=math.ceil(self._config.timeout_segundos),
                raise_exceptions=False,
                auto_referrals=False,
                read_only=True,
            )
            try:
                aceptado = conexion.bind()
                resultado = conexion.result or {}
            except Exception as error:  # noqa: BLE001 — a propósito: ver el docstring del módulo
                fallas.append(f"{servidor.host}: {_describir(error)}")
                _cerrar(conexion)
                if solo_si_no_se_envio and not isinstance(error, LDAPSocketOpenError):
                    # La conexión se abrió y el bind pudo llegar: el controlador quizá ya contó el
                    # fallo. No se repite la clave en otro controlador (el AD contaría dos).
                    break
                continue
            if aceptado:
                return conexion, ""
            if resultado.get("description") == "invalidCredentials":
                _cerrar(conexion)
                return None, resultado.get("message", "")
            # busy, unavailable, etc.: problema del servidor, no de las credenciales.
            fallas.append(f"{servidor.host}: {resultado.get('description', 'sin respuesta')}")
            _cerrar(conexion)
        raise DirectorioNoDisponible("ningún controlador respondió (" + "; ".join(fallas) + ")")

    def buscar(self, usuario):
        conexion, _ = self._bind(self._config.usuario_servicio, self._config.clave_servicio)
        if conexion is None:
            raise DirectorioNoDisponible("el directorio rechazó la cuenta de servicio")
        falla = None
        try:
            conexion.search(
                self._config.base_busqueda,
                filtro_busqueda(self._config, usuario),
                attributes=[self._config.atributo_cuenta, "objectGUID", *_ATRIBUTOS],
                size_limit=2,
            )
            descripcion = (conexion.result or {}).get("description")
            entradas = list(conexion.entries)
        except Exception as error:  # noqa: BLE001 — a propósito: ver el docstring del módulo
            falla = type(error).__name__
        finally:
            _cerrar(conexion)

        if falla is not None:
            raise DirectorioNoDisponible(f"la búsqueda falló: {falla}")
        if descripcion not in ("success", "sizeLimitExceeded"):
            raise DirectorioNoDisponible(f"la búsqueda falló: {descripcion}")
        if len(entradas) != 1:
            if len(entradas) > 1:
                logger.warning("Más de una cuenta coincide con el usuario ingresado; no se permite el ingreso.")
            return None
        entrada = entradas[0]
        nombre_cuenta = _texto(entrada, self._config.atributo_cuenta).lower()
        if not nombre_cuenta:
            logger.warning(
                "La cuenta %s no tiene %s; no se permite el ingreso.",
                entrada.entry_dn,
                self._config.atributo_cuenta,
            )
            return None
        guid = _guid(entrada)
        if not guid:
            logger.warning("La cuenta %s no tiene objectGUID legible; no se permite el ingreso.", entrada.entry_dn)
            return None
        return CuentaDirectorio(
            dn=entrada.entry_dn,
            usuario=nombre_cuenta,
            guid=guid,
            nombre=_texto(entrada, "givenName"),
            apellido=_texto(entrada, "sn"),
            correo=_texto(entrada, "mail"),
        )

    def politicas_bloqueo(self):
        """
        Políticas de bloqueo de cuentas del dominio, para el diagnóstico (diagnostico.py; el ingreso
        no las necesita). La primera es la del dominio (lockoutThreshold y
        lockoutObservationWindow del objeto del dominio); después, cada política granular (PSO) que
        la cuenta de servicio pueda VER en el Password Settings Container. Una PSO puede fijarle a
        un grupo un umbral menor que el del dominio. Ojo: en un AD real, por defecto solo los
        administradores ven las PSO, así que "ninguna PSO" puede significar "ninguna visible".
        """
        conexion, _ = self._bind(self._config.usuario_servicio, self._config.clave_servicio)
        if conexion is None:
            raise DirectorioNoDisponible("el directorio rechazó la cuenta de servicio")
        falla = None
        try:
            conexion.search("", "(objectClass=*)", search_scope=BASE, attributes=["defaultNamingContext"])
            dominio = conexion.entries[0]["defaultNamingContext"].value
            conexion.search(
                dominio,
                "(objectClass=domain)",
                search_scope=BASE,
                attributes=["lockoutThreshold", "lockoutObservationWindow"],
            )
            entrada = conexion.entries[0]
            politicas = [
                PoliticaBloqueo(
                    umbral=_entero(entrada, "lockoutThreshold", "dominio"),
                    ventana_segundos=_segundos(entrada, "lockoutObservationWindow", "dominio"),
                )
            ]
            conexion.search(
                f"CN=Password Settings Container,CN=System,{dominio}",
                "(objectClass=msDS-PasswordSettings)",
                search_scope=LEVEL,
                attributes=["cn", "msDS-LockoutThreshold", "msDS-LockoutObservationWindow"],
            )
            for pso in conexion.entries:
                origen = f"PSO {_texto(pso, 'cn') or pso.entry_dn}"
                politicas.append(
                    PoliticaBloqueo(
                        umbral=_entero(pso, "msDS-LockoutThreshold", origen),
                        ventana_segundos=_segundos(pso, "msDS-LockoutObservationWindow", origen),
                        origen=origen,
                    )
                )
        except AtributoIlegible as error:
            falla = str(error)
        except Exception as error:  # noqa: BLE001 — a propósito: ver el docstring del módulo
            falla = type(error).__name__
        finally:
            _cerrar(conexion)
        if falla is not None:
            raise DirectorioNoDisponible(f"no se pudo leer la política de bloqueo: {falla}")
        return politicas

    def verificar_clave(self, cuenta, clave):
        if not clave:
            return ResultadoClave.INCORRECTA
        conexion, mensaje = self._bind(cuenta.dn, clave, solo_si_no_se_envio=True)
        if conexion is not None:
            _cerrar(conexion)
            return ResultadoClave.CORRECTA
        return resultado_de_rechazo(mensaje)


def _describir(error):
    """
    Texto de diagnóstico para el log. Solo los errores de red/TLS llevan su mensaje (ej. "certificate
    verify failed: Missing Authority Key Identifier"), que es lo que Operaciones necesita para
    corregir un certificado; de cualquier otro error, solo el tipo, por si su mensaje arrastrara
    datos de la petición.
    """
    if isinstance(error, LDAPSocketOpenError | LDAPSocketReceiveError | LDAPSocketSendError):
        return f"{type(error).__name__}: {str(error)[:300]}"
    return type(error).__name__


def _texto(entrada, atributo):
    try:
        valor = entrada[atributo].value
    except (KeyError, LDAPException):
        return ""
    if isinstance(valor, list):
        valor = valor[0] if valor else ""
    return str(valor or "").strip()


class AtributoIlegible(Exception):
    """Un atributo obligatorio de una política de bloqueo vino vacío: no se pudo leer (permisos)."""


def _entero(entrada, atributo, origen):
    """
    Valor entero de un atributo OBLIGATORIO de una política. Si viene vacío, ldap3 lo devuelve así
    porque la cuenta de servicio no tiene permiso para leerlo: es un error, NUNCA un 0. Un 0 sería
    "no bloquea" y el diagnóstico daría por buena una PSO que sí bloquea (árbitro, ronda 3).
    """
    try:
        crudo = entrada[atributo].raw_values
    except (KeyError, LDAPException):
        crudo = []
    if not crudo:
        raise AtributoIlegible(f"{atributo} ilegible en {origen} (¿permisos de la cuenta de servicio?)")
    return int(crudo[0])


def _segundos(entrada, atributo, origen):
    # AD guarda los intervalos en unidades de 100 ns y en negativo.
    return abs(_entero(entrada, atributo, origen)) // 10_000_000


def _guid(entrada):
    """objectGUID como texto canónico (AD lo guarda en 16 bytes, little-endian en los 3 primeros
    campos: uuid.UUID(bytes_le=...))."""
    try:
        crudo = entrada["objectGUID"].raw_values
    except (KeyError, LDAPException):
        return ""
    if not crudo or len(crudo[0]) != 16:
        return ""
    return str(uuid.UUID(bytes_le=crudo[0]))


def _cerrar(conexion):
    # Cerrar es de mejor esfuerzo; ninguna excepción de ldap3 debe escapar (ver el docstring).
    with contextlib.suppress(Exception):
        conexion.unbind()
