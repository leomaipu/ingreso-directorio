"""
Valores, errores y puertos (interfaces) del ingreso por directorio. Sin Django ni LDAP: es lo que
comparten el caso de uso (ingreso.py), los adaptadores (adaptadores/ldap.py, o un doble en las
pruebas) y la integración con cada framework (django/).
"""

import enum
import unicodedata
from dataclasses import dataclass
from typing import Any, Protocol

# Más largo que cualquier UPN razonable; corta entradas absurdas antes de llegar al directorio.
LARGO_MAXIMO_USUARIO = 256


class DirectorioNoDisponible(Exception):
    """El directorio no respondió o respondió algo inesperado (red, TLS, cuenta de servicio). No
    dice nada sobre las credenciales del funcionario."""


class IngresoBloqueado(Exception):
    """La cuenta alcanzó el tope de claves erróneas de la app (ver limitador.py)."""


class ConfiguracionInvalida(Exception):
    """Falta configuración o es inválida. El mensaje lista TODOS los problemas, no solo el primero,
    y nunca incluye el valor de un secreto."""


class FormaUsuario(enum.Enum):
    CUENTA = "cuenta"  # nombre de cuenta (sAMAccountName): "fernanda.delvalle"
    UPN = "upn"  # nombre principal (userPrincipalName): "fernanda.delvalle@maipu.cl"


@dataclass(frozen=True)
class UsuarioIngresado:
    """Lo que el funcionario escribió en "Usuario", ya normalizado."""

    forma: FormaUsuario
    valor: str

    @classmethod
    def desde_texto(cls, texto):
        """
        Acepta las tres formas habituales en Windows y devuelve None si el texto no es usable:

            usuario            -> CUENTA "usuario"
            DOMINIO\\usuario    -> CUENTA "usuario" (el dominio NetBIOS se descarta)
            usuario@dominio    -> UPN "usuario@dominio"

        Siempre en minúsculas: AD no distingue mayúsculas, y así "Fernanda" y "fernanda" son la
        misma cuenta para el tope de intentos y para el usuario de Django.
        """
        texto = _texto_usable(texto)
        if texto is None:
            return None
        if "\\" in texto:
            cuenta = texto.rsplit("\\", 1)[1]
            return cls(FormaUsuario.CUENTA, cuenta) if cuenta and "@" not in cuenta else None
        if "@" in texto:
            local, _, dominio = texto.partition("@")
            return cls(FormaUsuario.UPN, texto) if local and dominio and "@" not in dominio else None
        return cls(FormaUsuario.CUENTA, texto)


def _texto_usable(texto):
    """El texto normalizado (NFC, sin espacios a los lados, en minúsculas), o None si no es texto,
    está vacío, es demasiado largo o trae caracteres de control, de formato o invisibles."""
    if not isinstance(texto, str):
        return None
    texto = unicodedata.normalize("NFC", texto).strip()
    if not texto or len(texto) > LARGO_MAXIMO_USUARIO:
        return None
    if any(unicodedata.category(c).startswith("C") for c in texto):
        return None
    return texto.lower()


@dataclass(frozen=True)
class CuentaDirectorio:
    """Cuenta habilitada y con acceso a la aplicación, tal como la devuelve el directorio."""

    dn: str
    usuario: str  # nombre de cuenta canónico, en minúsculas: será el nombre de usuario en la app
    # Identificador inmutable de la cuenta (objectGUID). El nombre se puede reutilizar si se borra
    # la cuenta y se crea otra; el GUID no.
    guid: str = ""
    nombre: str = ""
    apellido: str = ""
    correo: str = ""


@dataclass(frozen=True)
class PoliticaBloqueo:
    """Una política de bloqueo de cuentas: la del dominio o una granular (PSO). umbral=0 significa
    que no bloquea."""

    umbral: int
    ventana_segundos: int  # "restablecer el contador de bloqueos después de"
    origen: str = "dominio"


class ResultadoClave(enum.Enum):
    """Respuesta del directorio al verificar la clave. Solo INCORRECTA suma al tope de intentos:
    es la única que también suma al contador de bloqueo del AD."""

    CORRECTA = "correcta"
    INCORRECTA = "incorrecta"
    CUENTA_BLOQUEADA = "cuenta bloqueada en el directorio"
    CUENTA_DESHABILITADA = "cuenta deshabilitada"
    CUENTA_VENCIDA = "cuenta vencida"
    CLAVE_VENCIDA = "clave vencida"
    DEBE_CAMBIAR_CLAVE = "debe cambiar la clave"
    RECHAZADA = "rechazada por el directorio"


class Directorio(Protocol):
    """Puerto de salida: lo que el caso de uso necesita de un directorio. Ambos métodos lanzan
    DirectorioNoDisponible si no pueden responder."""

    def buscar(self, usuario: UsuarioIngresado) -> CuentaDirectorio | None:
        """La cuenta si existe, está habilitada y pertenece al grupo de acceso; si no, None."""
        ...

    def verificar_clave(self, cuenta: CuentaDirectorio, clave: str) -> ResultadoClave: ...


class FuentePoliticas(Protocol):
    """Puerto de salida para el diagnóstico: las políticas de bloqueo de cuentas del directorio."""

    def politicas_bloqueo(self) -> list[PoliticaBloqueo]: ...


class Cuentas(Protocol):
    """
    Puerto de salida hacia los usuarios de la aplicación anfitriona (en Django: auth.User; ver
    django/cuentas.py). El caso de uso no sabe cómo se guardan.
    """

    def es_local(self, nombre: str) -> bool:
        """True si ese nombre pertenece a una cuenta LOCAL de la app (no vinculada al directorio):
        el directorio nunca entra con ella ni le envía su clave."""
        ...

    def usuario_para(self, cuenta: CuentaDirectorio) -> Any | None:
        """El usuario de la app vinculado a la cuenta (creándolo la primera vez), o None si no
        corresponde que entre."""
        ...
