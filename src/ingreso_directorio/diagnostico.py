"""
Diagnóstico del ingreso por directorio, sin la clave de ningún funcionario. Es la lógica de
`manage.py probar_directorio` (django/management/commands/), sin Django ni LDAP: recibe la
configuración y el directorio, y devuelve un informe que cualquier interfaz puede mostrar.

Revisa que el directorio responda con la cuenta de servicio y que el tope de intentos quede por
debajo de TODAS las políticas de bloqueo visibles del AD (la del dominio y las granulares/PSO;
umbral y ventana), para que este ingreso nunca bloquee cuentas de Windows.

El AD cuenta las claves erróneas de una persona sumando TODAS las aplicaciones. Si otras
aplicaciones validan contra el mismo AD a personas que también están en el grupo de esta,
DIRECTORIO_FALLOS_OTRAS_APLICACIONES debe declarar la suma de sus topes: es lo que se agrega al tope
de esta aplicación al compararlo con el umbral.
"""

from dataclasses import dataclass, field
from typing import Protocol

from .config import ConfigDirectorio
from .dominio import (
    CuentaDirectorio,
    Directorio,
    FuentePoliticas,
    PoliticaBloqueo,
    UsuarioIngresado,
)

# Intentos que se dejan libres bajo el umbral del AD para los errores del propio funcionario (en su PC,
# en el correo…), que el AD suma a los de las aplicaciones.
MARGEN_MINIMO = 2

# La ventana de la app empieza al RESERVAR el intento y la del AD al procesar el bind, unos
# milisegundos después: con ventanas iguales quedaría una brecha del tamaño de esa latencia.
HOLGURA_VENTANA_SEGUNDOS = 60


@dataclass
class Informe:
    """Resultado del diagnóstico. `ok` solo si no hay problemas."""

    politicas: list[PoliticaBloqueo] = field(default_factory=list)
    problemas: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    usuario_consultado: str | None = None
    cuenta: CuentaDirectorio | None = None

    @property
    def ok(self):
        return not self.problemas


def revisar_contra_politicas(max_fallos, ventana_segundos, politicas, fallos_otras_aplicaciones=0):
    """
    Compara el tope total (el de esta app más el de las otras que comparten personas) con TODAS las
    políticas de bloqueo del AD, de forma conservadora: cualquier política que el tope pueda
    alcanzar, o a la que le deje menos de MARGEN_MINIMO intentos, es un problema, aunque quizá no
    aplique a los miembros del grupo de acceso.
    Devuelve (problemas, avisos): un problema significa que este ingreso PUEDE bloquear cuentas de
    Windows.
    """
    total = max_fallos + fallos_otras_aplicaciones
    descripcion_tope = (
        f"el tope ({max_fallos})"
        if not fallos_otras_aplicaciones
        else f"el tope total ({max_fallos} de esta app + {fallos_otras_aplicaciones} de otras)"
    )
    problemas, avisos = [], []
    for politica in politicas:
        donde = f"{politica.origen} del AD"
        if politica.umbral == 0:
            avisos.append(f"{donde}: no bloquea cuentas (umbral 0)")
            continue
        if total >= politica.umbral:
            problemas.append(f"{descripcion_tope} alcanza el umbral de bloqueo de {donde} ({politica.umbral})")
        elif politica.umbral - total < MARGEN_MINIMO:
            problemas.append(
                f"{donde}: solo {politica.umbral - total} intento(s) de margen entre {descripcion_tope} y el "
                f"umbral ({politica.umbral}); un error del funcionario en su PC más el tope lo bloquean"
            )
        if ventana_segundos < politica.ventana_segundos + HOLGURA_VENTANA_SEGUNDOS:
            problemas.append(
                f"DIRECTORIO_VENTANA_FALLOS_MINUTOS ({ventana_segundos // 60}) debe superar al menos en 1 minuto la "
                f"ventana de {donde} para olvidar fallos ({politica.ventana_segundos // 60} min)"
            )
    return problemas, avisos


class DirectorioDiagnosticable(Directorio, FuentePoliticas, Protocol):
    """Un directorio que además expone sus políticas de bloqueo (el adaptador LDAP lo es)."""


def diagnosticar(config: ConfigDirectorio, directorio: DirectorioDiagnosticable, usuario: str | None = None):
    """
    Arma el informe. Lanza DirectorioNoDisponible si el directorio no responde (conexión, TLS o
    cuenta de servicio): en ese caso no hay nada más que revisar.
    """
    informe = Informe(politicas=directorio.politicas_bloqueo())
    informe.problemas, informe.avisos = revisar_contra_politicas(
        config.max_fallos_por_cuenta,
        config.ventana_fallos_segundos,
        informe.politicas,
        config.fallos_otras_aplicaciones,
    )
    if not config.pso_revisadas:
        # En un AD real, por defecto solo los administradores ven las PSO, y con permisos por objeto
        # se pueden ver unas y no otras: lo visible nunca prueba que no haya más. Sin la
        # confirmación de Operaciones, el diagnóstico NO da el OK (árbitro, ronda 3).
        visibles = len(informe.politicas) - 1
        informe.problemas.append(
            f"la cuenta de servicio ve {visibles} política(s) granular(es) (PSO), pero puede haber otras que no "
            "ve; confirmar con Operaciones las PSO que aplican al grupo de acceso, ajustar el tope y la ventana, "
            "y fijar DIRECTORIO_PSO_REVISADAS=true"
        )
    if not config.fallos_otras_aplicaciones:
        informe.avisos.append(
            "DIRECTORIO_FALLOS_OTRAS_APLICACIONES=0: confirmar que ninguna otra aplicación valida contra este AD "
            "a personas de este grupo (el AD suma los fallos de todas)"
        )
    if usuario:
        informe.usuario_consultado = usuario
        ingresado = UsuarioIngresado.desde_texto(usuario)
        informe.cuenta = directorio.buscar(ingresado) if ingresado else None
    return informe
