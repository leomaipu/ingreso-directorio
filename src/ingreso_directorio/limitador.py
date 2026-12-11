"""
Tope de claves erróneas POR CUENTA del directorio, sin importar desde qué IP vengan.

Un limitador por usuario+IP (django-axes, por ejemplo) no protege la cuenta de Windows del
funcionario: el AD bloquea la cuenta tras N claves erróneas venidas de cualquier lado. Alguien que
pruebe desde varias IP podría bloquearle el computador a un funcionario usando este login. Este tope
corta ANTES de que el AD llegue a su umbral.

Dos reglas que lo hacen correcto (ambas encontradas por el árbitro adversarial, con un AD real):

1. El intento se RESERVA antes del bind, con un incremento atómico. Si solo se contaran los fallos
   ya confirmados, N peticiones simultáneas pasarían todas el chequeo antes de que alguna sumara,
   y todas llegarían al AD. Un intento que no termina en "clave incorrecta" devuelve su reserva.
2. La ventana es DESLIZANTE: se renueva con cada intento reservado. El AD olvida los fallos
   `reset-after` minutos después del ÚLTIMO fallo, no del primero; si la ventana de la app venciera
   antes, se le podrían mandar más fallos de los que tolera. Por eso
   DIRECTORIO_VENTANA_FALLOS_MINUTOS debe ser >= esa ventana del AD (lo revisa diagnostico.py). Los
   intentos RECHAZADOS por el tope no renuevan la ventana: el bloqueo termina solo, aunque alguien
   siga insistiendo.

El contador vive en un almacén compartido entre todos los procesos y nodos de la aplicación (puerto
`Contador`; en Django, su caché sobre Valkey/Redis). Si no responde, se lanza
DirectorioNoDisponible: el ingreso por directorio falla cerrado y las cuentas locales siguen
funcionando.
"""

import contextlib
import hashlib
from typing import Protocol

from .dominio import DirectorioNoDisponible


class Contador(Protocol):
    """
    Puerto de salida: un almacén de contadores con expiración, compartido entre procesos. Es el
    subconjunto de la API de caché de Django que se usa (django.core.cache.cache lo cumple tal cual):
    `incr`/`decr` lanzan ValueError si la clave no existe.
    """

    def add(self, clave: str, valor: int, timeout: int) -> bool: ...
    def set(self, clave: str, valor: int, timeout: int) -> None: ...
    def incr(self, clave: str) -> int: ...
    def decr(self, clave: str) -> int: ...
    def touch(self, clave: str, timeout: int) -> bool: ...
    def delete(self, clave: str) -> bool: ...


class LimitadorDeFallos:
    def __init__(self, cache: Contador, max_fallos: int, ventana_segundos: int, prefijo="directorio:fallos:"):
        self._cache = cache
        self._max_fallos = max_fallos
        self._ventana = ventana_segundos
        self._prefijo = prefijo

    def _clave(self, cuenta):
        # Hash solo para que la clave tenga largo y caracteres fijos; no es un secreto (el nombre
        # de una cuenta se puede adivinar).
        return self._prefijo + hashlib.sha256(cuenta.encode("utf-8")).hexdigest()

    def reservar_intento(self, cuenta):
        """True si la cuenta tiene cupo y el intento quedó reservado; False si alcanzó el tope."""
        clave = self._clave(cuenta)
        try:
            self._cache.add(clave, 0, self._ventana)
            try:
                usados = self._cache.incr(clave)
            except ValueError:  # expiró entre add() e incr()
                self._cache.set(clave, 1, self._ventana)
                usados = 1
            if usados > self._max_fallos:
                self._restar(clave)  # el rechazo no consume ni renueva la ventana
                return False
            self._cache.touch(clave, self._ventana)
            return True
        except Exception as error:  # noqa: BLE001 — cualquier falla de la caché: fallar cerrado
            falla = type(error).__name__
        raise DirectorioNoDisponible(f"la caché del tope de intentos no responde ({falla})")

    def devolver_intento(self, cuenta):
        """El intento reservado no fue una clave incorrecta: no cuenta para el tope."""
        # Si la clave expiró o la caché falló, no hay nada que devolver.
        with contextlib.suppress(Exception):
            self._restar(self._clave(cuenta))

    def _restar(self, clave):
        """
        Resta 1. El decr de la caché de Django no es atómico (EXISTS y después DECRBY): si la clave
        vence entre ambos, DECRBY la recrea en -1 y SIN expiración, y regalaría un intento en la
        ventana siguiente (árbitro, ronda 2). Un contador en 0 o menos no aporta nada: se borra.
        """
        try:
            restantes = self._cache.decr(clave)
        except ValueError:  # ya había vencido
            return
        if restantes <= 0:
            self._cache.delete(clave)

    def limpiar(self, cuenta):
        # Si la caché falló, a lo más el contador vence solo con la ventana.
        with contextlib.suppress(Exception):
            self._cache.delete(self._clave(cuenta))
