"""
ingreso_directorio: los funcionarios entran a una aplicación con su cuenta de red municipal (Active
Directory por LDAPS), sin que la aplicación guarde ni conozca más que lo necesario.

El directorio decide QUIÉN puede entrar (credenciales válidas y pertenencia al grupo de acceso de
esa aplicación); cada aplicación sigue decidiendo QUÉ ve cada persona con sus propios perfiles.

Capas (cada una depende solo de las de más arriba; ver README.md y docs/adr/):

    dominio.py          Valores, errores y puertos (Directorio, FuentePoliticas, Cuentas).
    config.py           La «flecha»: variables DIRECTORIO_* -> ConfigDirectorio validada.
    limitador.py        Tope de claves erróneas por cuenta (puerto Contador).
    ingreso.py          Caso de uso: buscar la cuenta, respetar el tope, verificar la clave.
    diagnostico.py      Revisión de la conexión y del tope frente a las políticas del AD.
    adaptadores/ldap.py Adaptador de Active Directory (ldap3). Lo único que conoce LDAP.
    django/             Integración opcional con Django (backend, modelo, comandos, admin).

La contraseña del funcionario nunca se guarda ni se registra: solo viaja del formulario al bind
LDAP (TLS con validación de certificado y nombre).
"""

from .config import ConfigDirectorio, leer_entorno
from .dominio import (
    ConfiguracionInvalida,
    CuentaDirectorio,
    Cuentas,
    Directorio,
    DirectorioNoDisponible,
    FormaUsuario,
    FuentePoliticas,
    IngresoBloqueado,
    PoliticaBloqueo,
    ResultadoClave,
    UsuarioIngresado,
)
from .ingreso import IngresoPorDirectorio
from .limitador import Contador, LimitadorDeFallos

__version__ = "0.1.0"  # x-release-please-version

# Nombres de variables locales y claves de diccionario que un recolector de errores (Sentry/GlitchTip)
# debe ocultar: la clave del funcionario, la de la cuenta de servicio (como atributo de ConfigDirectorio
# y como clave del mapa de leer_entorno) y la conexión LDAP (el repr de la de ldap3 la incluye).
CAMPOS_SENSIBLES = ("clave", "clave_servicio", "password_servicio", "conexion", "password")

__all__ = [
    "CAMPOS_SENSIBLES",
    "ConfigDirectorio",
    "ConfiguracionInvalida",
    "Contador",
    "CuentaDirectorio",
    "Cuentas",
    "Directorio",
    "DirectorioNoDisponible",
    "FormaUsuario",
    "FuentePoliticas",
    "IngresoBloqueado",
    "IngresoPorDirectorio",
    "LimitadorDeFallos",
    "PoliticaBloqueo",
    "ResultadoClave",
    "UsuarioIngresado",
    "leer_entorno",
]
