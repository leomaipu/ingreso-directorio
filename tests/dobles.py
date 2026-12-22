"""Dobles de prueba del directorio: implementan la interfaz dominio.Directorio en memoria."""

import uuid

from ingreso_directorio.dominio import (
    CuentaDirectorio,
    DirectorioNoDisponible,
    FormaUsuario,
    ResultadoClave,
)

CLAVE_BUENA = "Clave-Correcta-2026!"

# Backends de autenticación, para armar AUTHENTICATION_BACKENDS en las pruebas.
AXES = "axes.backends.AxesStandaloneBackend"
DIRECTORIO = "ingreso_directorio.django.backend.DirectorioBackend"
# Con el directorio habilitado, las cuentas locales van por CuentaLocalBackend (ver ajustes.py).
LOCAL = "ingreso_directorio.django.backend.CuentaLocalBackend"
MODEL_BACKEND = "django.contrib.auth.backends.ModelBackend"


class DirectorioFalso:
    """
    Un AD de mentira. `cuentas` son las que existen, están habilitadas y tienen acceso; `upn` mapea
    UPN -> nombre de cuenta. Registra cada bind para poder verificar que NO se consultó al
    directorio cuando no correspondía.
    """

    def __init__(self, cuentas=(), upn=None, rechazo=ResultadoClave.INCORRECTA, caido=False):
        self.cuentas = {c.usuario: c for c in cuentas}
        self.upn = dict(upn or {})
        self.rechazo = rechazo
        self.caido = caido
        self.busquedas = []
        self.binds = []

    def buscar(self, usuario):
        if self.caido:
            raise DirectorioNoDisponible("controladores inalcanzables (doble de prueba)")
        self.busquedas.append(usuario)
        nombre = usuario.valor if usuario.forma is FormaUsuario.CUENTA else self.upn.get(usuario.valor)
        return self.cuentas.get(nombre)

    def verificar_clave(self, cuenta, clave):
        if self.caido:
            raise DirectorioNoDisponible("controladores inalcanzables (doble de prueba)")
        self.binds.append(cuenta.usuario)
        return ResultadoClave.CORRECTA if clave == CLAVE_BUENA else self.rechazo


def cuenta(usuario="fernanda.delvalle", **datos):
    # GUID estable por nombre, como si el AD siempre devolviera la misma cuenta.
    datos.setdefault("guid", str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{usuario}.maipu.test")))
    datos.setdefault("nombre", "Fernanda")
    datos.setdefault("apellido", "Del Valle")
    datos.setdefault("correo", f"{usuario}@maipu.test")
    return CuentaDirectorio(dn=f"CN={usuario},CN=Users,DC=maipu,DC=test", usuario=usuario, **datos)
