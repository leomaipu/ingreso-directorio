"""Tope de claves erróneas por cuenta (limitador.LimitadorDeFallos) y su calibración con el AD."""

import threading
import time

import pytest
from django.core.cache import cache

from ingreso_directorio.dominio import DirectorioNoDisponible
from ingreso_directorio.limitador import LimitadorDeFallos


def limitador(max_fallos=3, ventana=60):
    return LimitadorDeFallos(cache, max_fallos, ventana_segundos=ventana)


def test_reserva_hasta_el_tope():
    tope = limitador()
    assert [tope.reservar_intento("fernanda") for _ in range(4)] == [True, True, True, False]


def test_es_por_cuenta():
    tope = limitador(max_fallos=1)
    assert tope.reservar_intento("fernanda")
    assert not tope.reservar_intento("fernanda")
    assert tope.reservar_intento("thomas")


def test_devolver_libera_el_cupo():
    tope = limitador(max_fallos=1)
    assert tope.reservar_intento("fernanda")
    tope.devolver_intento("fernanda")
    assert tope.reservar_intento("fernanda")


def test_limpiar_reinicia_el_conteo():
    tope = limitador(max_fallos=1)
    tope.reservar_intento("fernanda")
    tope.limpiar("fernanda")
    assert tope.reservar_intento("fernanda")


def test_la_reserva_es_atomica_con_concurrencia():
    # Regresión (árbitro, ALTA 1): con "chequear y después sumar", N hilos simultáneos pasaban
    # todos el chequeo. Con la reserva atómica, nunca más de max_fallos.
    tope = limitador(max_fallos=3)
    barrera = threading.Barrier(20)
    aceptados = []

    def intentar():
        barrera.wait()
        aceptados.append(tope.reservar_intento("fernanda"))

    hilos = [threading.Thread(target=intentar) for _ in range(20)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    assert aceptados.count(True) == 3


def test_la_ventana_es_deslizante():
    # Regresión (árbitro, ALTA 2): el AD olvida los fallos N minutos después del ÚLTIMO, así que la
    # ventana de la app también debe contarse desde el último intento.
    tope = limitador(max_fallos=2, ventana=2)
    assert tope.reservar_intento("fernanda")
    time.sleep(1.2)
    assert tope.reservar_intento("fernanda")  # renueva la ventana: vence 2 s después de ESTE
    time.sleep(1.2)  # 2,4 s desde el primero: con ventana fija ya habría vencido
    assert not tope.reservar_intento("fernanda")


def test_los_intentos_rechazados_no_alargan_el_bloqueo():
    tope = limitador(max_fallos=1, ventana=2)
    assert tope.reservar_intento("fernanda")
    time.sleep(1.2)
    assert not tope.reservar_intento("fernanda")  # rechazado: NO renueva la ventana
    time.sleep(1.2)
    assert tope.reservar_intento("fernanda")  # venció a los 2 s del intento aceptado


def test_la_cache_no_guarda_el_nombre_de_la_cuenta():
    limitador().reservar_intento("fernanda.delvalle")
    claves = list(cache._cache.keys())  # LocMemCache en las pruebas
    assert claves and not any("fernanda" in clave for clave in claves)


class CacheCaida:
    def __getattr__(self, nombre):
        def falla(*args, **kwargs):
            raise ConnectionError("Valkey no responde")

        return falla


def test_cache_caida_falla_cerrado():
    # Regresión (árbitro, BAJA 6): sin caché no hay tope, y sin tope no se consulta al AD.
    with pytest.raises(DirectorioNoDisponible, match="caché"):
        LimitadorDeFallos(CacheCaida(), 3, 60).reservar_intento("fernanda")
    # Devolver y limpiar son de mejor esfuerzo: no lanzan.
    LimitadorDeFallos(CacheCaida(), 3, 60).devolver_intento("fernanda")
    LimitadorDeFallos(CacheCaida(), 3, 60).limpiar("fernanda")


class CacheQueVenceEntreExistsYDecr:
    """Imita la carrera del decr de la caché de Django (EXISTS y después DECRBY): la clave vence entre
    ambos y DECRBY la recrea en -1, sin expiración."""

    def __init__(self):
        self.valores = {}

    def decr(self, clave):
        self.valores[clave] = -1
        return -1

    def delete(self, clave):
        self.valores.pop(clave, None)


def test_un_contador_que_queda_en_cero_o_negativo_se_borra():
    # Regresión (árbitro, ronda 2): el -1 sin expiración regalaba un intento en la ventana siguiente.
    cache_falsa = CacheQueVenceEntreExistsYDecr()
    tope = LimitadorDeFallos(cache_falsa, 3, 60)
    tope.devolver_intento("fernanda")
    assert cache_falsa.valores == {}


def test_devolver_el_unico_intento_borra_la_clave():
    tope = limitador()
    tope.reservar_intento("fernanda")
    tope.devolver_intento("fernanda")
    assert cache.get(tope._clave("fernanda")) is None
