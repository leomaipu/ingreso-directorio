"""
Caso de uso: un funcionario ingresa con su cuenta del directorio.

No conoce LDAP ni Django: recibe por constructor sus tres colaboradores, todos puertos (ver
dominio.py y limitador.py):

    directorio  (Directorio)          busca la cuenta y verifica la clave
    limitador   (LimitadorDeFallos)   tope de claves erróneas por cuenta
    cuentas     (Cuentas)             los usuarios de la aplicación anfitriona
"""

import logging

from .dominio import Cuentas, Directorio, IngresoBloqueado, ResultadoClave, UsuarioIngresado
from .limitador import LimitadorDeFallos

logger = logging.getLogger("ingreso_directorio")


class IngresoPorDirectorio:
    def __init__(self, directorio: Directorio, limitador: LimitadorDeFallos, cuentas: Cuentas):
        self._directorio = directorio
        self._limitador = limitador
        self._cuentas = cuentas

    def autenticar(self, texto_usuario, clave):
        """
        El usuario de la app si las credenciales son válidas y la cuenta tiene acceso;
        None en cualquier otro caso. Lanza IngresoBloqueado si la cuenta alcanzó el tope de
        intentos, y DirectorioNoDisponible si el directorio (o la caché del tope) no responde.
        """
        usuario = UsuarioIngresado.desde_texto(texto_usuario)
        # Una clave vacía nunca llega al directorio: en LDAP un bind simple sin clave es un bind
        # ANÓNIMO, que algunos servidores aceptan como "exitoso".
        if usuario is None or not isinstance(clave, str) or not clave:
            return None

        cuenta = self._directorio.buscar(usuario)
        if cuenta is None:
            logger.info("Ingreso rechazado: la cuenta no existe, está deshabilitada o no está en el grupo de acceso.")
            return None

        # Una cuenta LOCAL con el mismo nombre (ej. el superusuario de emergencia) se autentica por
        # otro lado: su clave local nunca se envía al AD, ni consume el tope del funcionario homónimo.
        if self._cuentas.es_local(cuenta.usuario):
            logger.info("%s es una cuenta local de la aplicación: no se consulta al directorio.", cuenta.usuario)
            return None

        if not self._limitador.reservar_intento(cuenta.usuario):
            logger.warning(
                "Ingreso bloqueado: la cuenta %s alcanzó el tope de claves erróneas; no se consulta al directorio.",
                cuenta.usuario,
            )
            raise IngresoBloqueado(cuenta.usuario)

        # Si el bind falla (DirectorioNoDisponible), el intento NO se devuelve: un timeout de
        # respuesta puede llegar después de que el controlador ya contó el fallo, y lo conservador es
        # suponer que el AD lo contó.
        resultado = self._directorio.verificar_clave(cuenta, clave)
        if resultado is ResultadoClave.CORRECTA:
            self._limitador.limpiar(cuenta.usuario)
            return self._cuentas.usuario_para(cuenta)
        if resultado is not ResultadoClave.INCORRECTA:
            # Clave vencida, por cambiar, cuenta bloqueada…: el AD no lo suma a su contador.
            self._limitador.devolver_intento(cuenta.usuario)
        logger.info("Ingreso rechazado para %s: %s.", cuenta.usuario, resultado.value)
        return None
