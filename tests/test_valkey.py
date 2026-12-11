"""
El tope contra Valkey REAL (RedisCache de Django), el único tipo de caché que la librería acepta en
producción, con varios PROCESOS a la vez, como los workers de gunicorn. Se salta sin
DIRECTORIO_PRUEBAS_VALKEY (ej. redis://127.0.0.1:6379/0); la CI lo levanta siempre.
"""

import multiprocessing
import os
import uuid

import pytest
from django.core.cache.backends.redis import RedisCache

from ingreso_directorio.limitador import LimitadorDeFallos

VALKEY = os.environ.get("DIRECTORIO_PRUEBAS_VALKEY", "")
pytestmark = pytest.mark.skipif(not VALKEY, reason="sin Valkey de pruebas (DIRECTORIO_PRUEBAS_VALKEY)")


def _cache():
    return RedisCache(VALKEY, {})


def _intentar(cuenta, inicio, resultados):
    limitador = LimitadorDeFallos(_cache(), 3, 60)
    inicio.wait()
    resultados.put(sum(limitador.reservar_intento(cuenta) for _ in range(5)))


def test_varios_procesos_no_superan_el_tope():
    cuenta = f"concurrente-{uuid.uuid4().hex}"
    contexto = multiprocessing.get_context("fork")
    inicio, resultados = contexto.Barrier(6), contexto.Queue()
    procesos = [contexto.Process(target=_intentar, args=(cuenta, inicio, resultados)) for _ in range(6)]
    for proceso in procesos:
        proceso.start()
    for proceso in procesos:
        proceso.join(30)
    assert sum(resultados.get(timeout=5) for _ in procesos) == 3  # 6 procesos x 5 intentos: solo 3


def test_devolver_y_limpiar_con_valkey():
    cuenta = f"cuenta-{uuid.uuid4().hex}"
    limitador = LimitadorDeFallos(_cache(), 1, 60)
    assert limitador.reservar_intento(cuenta)
    assert not limitador.reservar_intento(cuenta)
    limitador.devolver_intento(cuenta)
    assert limitador.reservar_intento(cuenta)
    limitador.limpiar(cuenta)
    assert limitador.reservar_intento(cuenta)


def test_la_ventana_vence_en_valkey():
    cuenta = f"ventana-{uuid.uuid4().hex}"
    cache = _cache()
    LimitadorDeFallos(cache, 3, 60).reservar_intento(cuenta)
    clave = next(iter(cache._cache.get_client().keys("*" + "directorio:fallos:*")), None)
    assert clave is not None and 0 < cache._cache.get_client().ttl(clave) <= 60
