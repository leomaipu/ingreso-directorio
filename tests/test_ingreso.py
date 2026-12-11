"""Caso de uso del ingreso (ingreso.IngresoPorDirectorio), con un directorio en memoria."""

import contextlib
import threading

import pytest
from django.core.cache import cache

from ingreso_directorio.dominio import DirectorioNoDisponible, IngresoBloqueado, ResultadoClave
from ingreso_directorio.ingreso import IngresoPorDirectorio
from ingreso_directorio.limitador import LimitadorDeFallos

from dobles import CLAVE_BUENA, DirectorioFalso, cuenta


class UsuarioDjango:
    def __init__(self, cuenta):
        self.cuenta = cuenta


class CuentasFalsas:
    """Doble del puerto Cuentas."""

    def __init__(self, usuario_para_cuenta, cuentas_locales):
        self._usuario_para_cuenta = usuario_para_cuenta
        self._locales = cuentas_locales

    def es_local(self, nombre):
        return nombre in self._locales

    def usuario_para(self, cuenta):
        return self._usuario_para_cuenta(cuenta)


def armar(directorio, max_fallos=3, usuario_para_cuenta=UsuarioDjango, cuentas_locales=()):
    return IngresoPorDirectorio(
        directorio,
        LimitadorDeFallos(cache, max_fallos, 60),
        CuentasFalsas(usuario_para_cuenta, cuentas_locales),
    )


@pytest.fixture
def ad():
    return DirectorioFalso([cuenta("fernanda.delvalle"), cuenta("jperez")], upn={"juan.perez@maipu.test": "jperez"})


def test_credenciales_correctas(ad):
    usuario = armar(ad).autenticar("fernanda.delvalle", CLAVE_BUENA)
    assert usuario.cuenta.usuario == "fernanda.delvalle"


@pytest.mark.parametrize("texto", ["Fernanda.DelValle", "MAIPU\\fernanda.delvalle", "  fernanda.delvalle "])
def test_variantes_del_usuario(ad, texto):
    assert armar(ad).autenticar(texto, CLAVE_BUENA).cuenta.usuario == "fernanda.delvalle"


def test_upn_entra_con_la_cuenta_canonica(ad):
    assert armar(ad).autenticar("Juan.Perez@maipu.test", CLAVE_BUENA).cuenta.usuario == "jperez"


def test_sin_acceso_al_panel_no_verifica_la_clave(ad):
    assert armar(ad).autenticar("fuera", CLAVE_BUENA) is None
    assert ad.binds == []


@pytest.mark.parametrize("clave", ["", None, 123])
def test_clave_vacia_o_no_texto_nunca_llega_al_directorio(ad, clave):
    # Un bind LDAP sin clave es ANÓNIMO y algunos servidores lo aceptan como exitoso.
    assert armar(ad).autenticar("fernanda.delvalle", clave) is None
    assert ad.busquedas == [] and ad.binds == []


@pytest.mark.parametrize("texto", ["", "   ", None, "a\x00b"])
def test_usuario_invalido_nunca_llega_al_directorio(ad, texto):
    assert armar(ad).autenticar(texto, CLAVE_BUENA) is None
    assert ad.busquedas == []


def test_clave_incorrecta(ad):
    assert armar(ad).autenticar("fernanda.delvalle", "mala") is None


class TestTopeDeIntentos:
    def test_al_llegar_al_tope_deja_de_consultar_al_directorio(self, ad):
        ingreso = armar(ad, max_fallos=3)
        for _ in range(3):
            assert ingreso.autenticar("fernanda.delvalle", "mala") is None
        assert len(ad.binds) == 3
        with pytest.raises(IngresoBloqueado):
            ingreso.autenticar("fernanda.delvalle", "mala")
        # Ni siquiera con la clave correcta: el bloqueo corta antes del bind.
        with pytest.raises(IngresoBloqueado):
            ingreso.autenticar("fernanda.delvalle", CLAVE_BUENA)
        assert len(ad.binds) == 3

    def test_las_variantes_del_usuario_comparten_el_tope(self, ad):
        ingreso = armar(ad, max_fallos=3)
        for texto in ("fernanda.delvalle", "FERNANDA.DELVALLE", "MAIPU\\Fernanda.DelValle"):
            ingreso.autenticar(texto, "mala")
        with pytest.raises(IngresoBloqueado):
            ingreso.autenticar("fernanda.delvalle", CLAVE_BUENA)

    def test_upn_y_cuenta_comparten_el_tope(self, ad):
        ingreso = armar(ad, max_fallos=2)
        ingreso.autenticar("jperez", "mala")
        ingreso.autenticar("juan.perez@maipu.test", "mala")
        with pytest.raises(IngresoBloqueado):
            ingreso.autenticar("jperez", CLAVE_BUENA)

    def test_un_ingreso_correcto_reinicia_el_conteo(self, ad):
        ingreso = armar(ad, max_fallos=3)
        for _ in range(2):
            ingreso.autenticar("fernanda.delvalle", "mala")
        assert ingreso.autenticar("fernanda.delvalle", CLAVE_BUENA) is not None
        for _ in range(2):
            ingreso.autenticar("fernanda.delvalle", "mala")
        assert ingreso.autenticar("fernanda.delvalle", CLAVE_BUENA) is not None

    @pytest.mark.parametrize(
        "rechazo",
        [ResultadoClave.CLAVE_VENCIDA, ResultadoClave.DEBE_CAMBIAR_CLAVE, ResultadoClave.CUENTA_BLOQUEADA],
    )
    def test_solo_las_claves_incorrectas_suman(self, rechazo):
        # Clave vencida / por cambiar: el AD solo lo dice si la clave ERA correcta, y no suma a su
        # contador de bloqueo. Que tampoco sume al nuestro.
        ad = DirectorioFalso([cuenta("fernanda.delvalle")], rechazo=rechazo)
        ingreso = armar(ad, max_fallos=1)
        for _ in range(3):
            assert ingreso.autenticar("fernanda.delvalle", "x") is None

    def test_el_tope_es_por_cuenta(self, ad):
        ingreso = armar(ad, max_fallos=1)
        ingreso.autenticar("fernanda.delvalle", "mala")
        assert ingreso.autenticar("jperez", CLAVE_BUENA) is not None


def test_directorio_caido_se_propaga(ad):
    ad.caido = True
    with pytest.raises(DirectorioNoDisponible):
        armar(ad).autenticar("fernanda.delvalle", CLAVE_BUENA)


def test_si_el_ad_cae_durante_el_bind_el_intento_cuenta(ad):
    # Conservador (árbitro, ronda 2): un timeout de respuesta puede llegar después de que el
    # controlador ya contó el fallo; se supone que lo contó.
    class CaeAlVerificar(DirectorioFalso):
        def verificar_clave(self, cuenta, clave):
            raise DirectorioNoDisponible("se cortó la conexión")

    ingreso = armar(CaeAlVerificar([cuenta("fernanda.delvalle")]), max_fallos=1)
    with pytest.raises(DirectorioNoDisponible):
        ingreso.autenticar("fernanda.delvalle", "x")
    with pytest.raises(IngresoBloqueado):
        armar(ad, max_fallos=1).autenticar("fernanda.delvalle", CLAVE_BUENA)


class TestCuentaLocalHomonima:
    # Regresión (árbitro, MEDIA 4): una cuenta LOCAL con el mismo nombre que una del AD no debe
    # mandar su clave al AD ni consumir el tope del funcionario homónimo.
    def test_no_consulta_al_directorio_ni_consume_el_tope(self, ad):
        ingreso = armar(ad, max_fallos=1, cuentas_locales={"fernanda.delvalle"})
        for _ in range(5):
            assert ingreso.autenticar("fernanda.delvalle", "clave-local") is None
        assert ad.binds == []

    def test_el_funcionario_del_ad_no_pierde_intentos(self, ad):
        armar(ad, max_fallos=1, cuentas_locales={"fernanda.delvalle"}).autenticar("fernanda.delvalle", "x")
        assert armar(ad, max_fallos=1).autenticar("fernanda.delvalle", CLAVE_BUENA) is not None


def test_carrera_no_supera_el_tope():
    # Regresión (árbitro, ALTA 1): 12 ingresos simultáneos con clave errónea. Con el chequeo
    # separado de la suma, los 12 llegaban al AD; con la reserva atómica, solo el tope.
    barrera_bind = threading.Barrier(3, timeout=5)

    class BindLento(DirectorioFalso):
        def verificar_clave(self, cuenta, clave):
            # Los que pasan el tope se esperan dentro del "bind".
            with contextlib.suppress(threading.BrokenBarrierError):
                barrera_bind.wait()
            return super().verificar_clave(cuenta, clave)

    ad = BindLento([cuenta("fernanda.delvalle")])
    ingreso = armar(ad, max_fallos=3)
    inicio = threading.Barrier(12)

    def intentar():
        inicio.wait()
        with contextlib.suppress(IngresoBloqueado):
            ingreso.autenticar("fernanda.delvalle", "mala")

    hilos = [threading.Thread(target=intentar) for _ in range(12)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    assert len(ad.binds) == 3


def test_sin_usuario_de_django_no_ingresa(ad):
    # Ej. el nombre corresponde a una cuenta local (ver cuentas.py): None, no un error.
    assert armar(ad, usuario_para_cuenta=lambda c: None).autenticar("fernanda.delvalle", CLAVE_BUENA) is None


def test_los_logs_nunca_incluyen_la_clave(ad, registro):
    ingreso = armar(ad, max_fallos=2)
    ingreso.autenticar("fernanda.delvalle", CLAVE_BUENA)
    ingreso.autenticar("fernanda.delvalle", "Clave-Equivocada-XYZ")
    ingreso.autenticar("fernanda.delvalle", "Clave-Equivocada-XYZ")
    with pytest.raises(IngresoBloqueado):
        ingreso.autenticar("fernanda.delvalle", "Clave-Equivocada-XYZ")
    assert len(registro.records) >= 3
    assert CLAVE_BUENA not in registro.text and "Clave-Equivocada-XYZ" not in registro.text
