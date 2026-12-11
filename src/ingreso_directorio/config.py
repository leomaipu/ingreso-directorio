"""
Configuración del ingreso por directorio: es la «flecha» que cada aplicación apunta a su directorio.

Todo viene de variables de entorno DIRECTORIO_*: servidores, CA,
cuenta de servicio, grupo de acceso y tope de intentos. El código de la aplicación no cambia al
pasar de un directorio de pruebas al de producción, ni de una aplicación a otra.

Sin Django ni LDAP. Dos pasos separados a propósito:

    leer_entorno(entorno)            texto -> valores tipados (dict); falla si un valor no se
                                     puede interpretar (ej. un número mal escrito).
    ConfigDirectorio.desde_mapa(d)   valida el conjunto y arma la configuración inmutable.

Así un framework puede guardar el dict en sus ajustes (y las pruebas cambiarlo) y validar recién
cuando el ingreso por directorio está habilitado.
"""

import ipaddress
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .dominio import ConfiguracionInvalida

PREFIJO = "DIRECTORIO_"

# Nombres de atributo LDAP: letras, dígitos y guion. Van dentro del filtro de búsqueda, así que
# un valor raro desde el entorno podría alterar el filtro.
_ATRIBUTO_LDAP = re.compile(r"^[A-Za-z][A-Za-z0-9-]*$")
_VERDADERO = frozenset({"1", "true", "si", "sí", "yes", "on"})
_FALSO = frozenset({"0", "false", "no", "off", ""})

# Nombre de la variable sin DIRECTORIO_ -> (tipo, valor por defecto). El nombre es también su clave
# en el mapa, salvo las de _CLAVE_EN_MAPA.
_VARIABLES = {
    "HABILITADO": ("bool", False),
    "CUENTAS_LOCALES": ("bool", True),
    "SERVIDORES": ("lista", ()),
    "CA_ARCHIVO": ("texto", ""),
    "USUARIO_SERVICIO": ("texto", ""),
    "CLAVE_SERVICIO": ("secreto", ""),
    "BASE_BUSQUEDA": ("texto", ""),
    "GRUPO_DN": ("texto", ""),
    "GRUPOS_ANIDADOS": ("bool", True),
    "ATRIBUTO_CUENTA": ("texto", "sAMAccountName"),
    "ATRIBUTO_UPN": ("texto", "userPrincipalName"),
    "TIMEOUT_SEGUNDOS": ("decimal", 5.0),
    "MAX_FALLOS_POR_CUENTA": ("entero", 3),
    "VENTANA_FALLOS_MINUTOS": ("entero", 35),
    "FALLOS_OTRAS_APLICACIONES": ("entero", 0),
    "PSO_REVISADAS": ("bool", False),
    "CACHE": ("texto", "default"),
}
# La clave de servicio va en el mapa como PASSWORD_SERVICIO: el filtro de Django que oculta secretos
# en los informes de error (SafeExceptionReporterFilter) reconoce "PASS", no "CLAVE" (árbitro, ronda 1).
_CLAVE_EN_MAPA = {"CLAVE_SERVICIO": "PASSWORD_SERVICIO"}


def leer_entorno(entorno: Mapping[str, str] | None = None) -> dict:
    """
    Lee las variables DIRECTORIO_* y devuelve sus valores tipados (con los valores por defecto para
    las que faltan o están vacías). Lanza ConfiguracionInvalida con todas las que no se pueden interpretar; el
    mensaje nombra la variable pero nunca muestra su valor (podría ser la clave de servicio).
    """
    entorno = os.environ if entorno is None else entorno
    valores, problemas = {}, []
    for variable, (tipo, defecto) in _VARIABLES.items():
        nombre = PREFIJO + variable
        clave = _CLAVE_EN_MAPA.get(variable, variable)
        crudo = entorno.get(nombre)
        if crudo is None or not crudo.strip():
            # Vacía = no definida: "DIRECTORIO_CUENTAS_LOCALES=" no apaga en silencio las cuentas locales.
            valores[clave] = defecto
            continue
        try:
            valores[clave] = _convertir(crudo, tipo)
        except ValueError:
            problemas.append(f"{nombre} no es un valor válido de tipo {tipo}")
    if problemas:
        raise ConfiguracionInvalida("Ingreso por directorio mal configurado: " + "; ".join(problemas) + ".")
    return valores


def variables_desconocidas(entorno: Mapping[str, str] | None = None) -> list[str]:
    """Las variables DIRECTORIO_* que la librería no conoce (probablemente mal escritas: una errata
    deja el valor por defecto sin avisar). El diagnóstico las informa."""
    entorno = os.environ if entorno is None else entorno
    conocidas = {PREFIJO + variable for variable in _VARIABLES}
    return sorted(nombre for nombre in entorno if nombre.startswith(PREFIJO) and nombre not in conocidas)


def _a_bool(texto):
    if texto.lower() in _VERDADERO:
        return True
    if texto.lower() in _FALSO:
        return False
    raise ValueError(texto)


_CONVERSORES = {
    "bool": _a_bool,
    "lista": lambda texto: tuple(parte.strip() for parte in texto.split(",") if parte.strip()),
    "entero": int,
    "decimal": float,
    "texto": str,
}


def _convertir(crudo, tipo):
    if tipo == "secreto":
        return crudo  # tal cual: una clave puede tener espacios a los lados
    return _CONVERSORES[tipo](crudo.strip())


@dataclass(frozen=True)
class ConfigDirectorio:
    servidores: tuple[str, ...]
    ca_archivo: str
    usuario_servicio: str
    # repr=False: la configuración puede terminar en un log o en una variable local que GlitchTip
    # captura; la clave de la cuenta de servicio no debe aparecer en ninguno.
    clave_servicio: str = field(repr=False)
    base_busqueda: str
    grupo_dn: str
    grupos_anidados: bool = True
    atributo_cuenta: str = "sAMAccountName"
    atributo_upn: str = "userPrincipalName"
    timeout_segundos: float = 5.0
    max_fallos_por_cuenta: int = 3
    ventana_fallos_segundos: int = 35 * 60
    # Suma de los topes de OTRAS aplicaciones que validan contra el mismo AD a personas de este
    # grupo: el AD suma los fallos de todas (ver diagnostico.py).
    fallos_otras_aplicaciones: int = 0
    pso_revisadas: bool = False

    @classmethod
    def desde_entorno(cls, entorno: Mapping[str, str] | None = None):
        return cls.desde_mapa(leer_entorno(entorno))

    @classmethod
    def desde_mapa(cls, valores: Mapping):
        """Arma y valida la configuración desde un mapa como el de leer_entorno(). Lanza
        ConfiguracionInvalida con TODO lo que falte o esté mal, no solo el primer problema."""
        config = cls(
            servidores=tuple(s.strip() for s in valores.get("SERVIDORES", ()) if s.strip()),
            ca_archivo=valores.get("CA_ARCHIVO", ""),
            usuario_servicio=valores.get("USUARIO_SERVICIO", ""),
            clave_servicio=valores.get("PASSWORD_SERVICIO", ""),
            base_busqueda=valores.get("BASE_BUSQUEDA", ""),
            grupo_dn=valores.get("GRUPO_DN", ""),
            grupos_anidados=bool(valores.get("GRUPOS_ANIDADOS", True)),
            atributo_cuenta=valores.get("ATRIBUTO_CUENTA", "sAMAccountName"),
            atributo_upn=valores.get("ATRIBUTO_UPN", "userPrincipalName"),
            timeout_segundos=valores.get("TIMEOUT_SEGUNDOS", 5.0),
            max_fallos_por_cuenta=valores.get("MAX_FALLOS_POR_CUENTA", 3),
            ventana_fallos_segundos=int(valores.get("VENTANA_FALLOS_MINUTOS", 35)) * 60,
            fallos_otras_aplicaciones=valores.get("FALLOS_OTRAS_APLICACIONES", 0),
            pso_revisadas=bool(valores.get("PSO_REVISADAS", False)),
        )
        config.validar()
        return config

    def validar(self):
        problemas = [
            *self._problemas_servidores(),
            *self._problemas_ca(),
            *self._problemas_obligatorios(),
            *self._problemas_atributos(),
            *self._problemas_limites(),
        ]
        if problemas:
            raise ConfiguracionInvalida("Ingreso por directorio mal configurado: " + "; ".join(problemas) + ".")

    def _problemas_servidores(self):
        if not self.servidores:
            return ["DIRECTORIO_SERVIDORES está vacío"]
        # Sin el valor en el mensaje: una URL con usuario:clave@ no debe terminar en un log.
        return [
            "servidor no válido en DIRECTORIO_SERVIDORES (se exige ldaps://nombre[:puerto])"
            for servidor in self.servidores
            if not _servidor_valido(servidor)
        ]

    def _problemas_ca(self):
        if not self.ca_archivo:
            return ["DIRECTORIO_CA_ARCHIVO está vacío"]
        if not os.path.isfile(self.ca_archivo) or not os.access(self.ca_archivo, os.R_OK):
            return [f"DIRECTORIO_CA_ARCHIVO no existe o no se puede leer: {self.ca_archivo}"]
        return []

    def _problemas_obligatorios(self):
        return [
            f"{nombre} está vacío"
            for nombre, valor in (
                ("DIRECTORIO_USUARIO_SERVICIO", self.usuario_servicio),
                ("DIRECTORIO_CLAVE_SERVICIO", self.clave_servicio),
                ("DIRECTORIO_BASE_BUSQUEDA", self.base_busqueda),
                ("DIRECTORIO_GRUPO_DN", self.grupo_dn),
            )
            if not valor
        ]

    def _problemas_atributos(self):
        return [
            f"{nombre} no es un nombre de atributo LDAP válido: {valor!r}"
            for nombre, valor in (
                ("DIRECTORIO_ATRIBUTO_CUENTA", self.atributo_cuenta),
                ("DIRECTORIO_ATRIBUTO_UPN", self.atributo_upn),
            )
            if not _ATRIBUTO_LDAP.match(valor or "")
        ]

    def _problemas_limites(self):
        problemas = []
        if not 0 < self.timeout_segundos <= 60:
            problemas.append("DIRECTORIO_TIMEOUT_SEGUNDOS debe estar entre 0 y 60")
        if self.max_fallos_por_cuenta < 1:
            problemas.append("DIRECTORIO_MAX_FALLOS_POR_CUENTA debe ser 1 o más")
        if self.ventana_fallos_segundos < 60:
            problemas.append("DIRECTORIO_VENTANA_FALLOS_MINUTOS debe ser 1 o más")
        if self.fallos_otras_aplicaciones < 0:
            problemas.append("DIRECTORIO_FALLOS_OTRAS_APLICACIONES no puede ser negativo")
        return problemas


def _servidor_valido(servidor):
    """Exactamente ldaps://nombre[:puerto]: solo LDAPS (la clave del funcionario viaja en el bind y
    nunca debe ir sin TLS), y nada que el adaptador no use (credenciales, ruta, query, fragmento)."""
    try:
        partes = urlsplit(servidor)
        puerto = partes.port  # lanza ValueError si no es un número entre 0 y 65535
    except ValueError:
        return False
    return (
        partes.scheme == "ldaps"
        and _nombre_de_host_valido(partes.hostname or "")
        and partes.username is None
        and partes.password is None
        and partes.path in ("", "/")
        and not partes.query
        and not partes.fragment
        and (puerto is None or puerto > 0)
    )


_ETIQUETA_DNS = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def _nombre_de_host_valido(nombre):
    """Nombre DNS (etiquetas de letras, dígitos y guiones) o dirección IP. Nada de espacios u otros
    caracteres que la validación de urlsplit deja pasar y ldap3 rechaza recién al conectarse."""
    try:
        ipaddress.ip_address(nombre)
        return True
    except ValueError:
        pass
    return 0 < len(nombre) <= 253 and all(_ETIQUETA_DNS.match(etiqueta) for etiqueta in nombre.split("."))
