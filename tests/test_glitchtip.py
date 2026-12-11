"""
Un recolector de errores (GlitchTip, con el SDK de Sentry) nunca recibe la clave del funcionario ni
la de la cuenta de servicio, si la aplicación agrega CAMPOS_SENSIBLES a su lista de ocultamiento
(ver docs/integrar-en-django.md).

Se captura un evento REAL con sentry_sdk (no un diccionario armado a mano) y se revisa el sobre
completo que se enviaría. El transporte es una lista en memoria: no sale nada a la red.
"""

import uuid

import pytest
import sentry_sdk
from sentry_sdk.scrubber import DEFAULT_DENYLIST, EventScrubber
from sentry_sdk.transport import Transport

from ingreso_directorio import CAMPOS_SENSIBLES, leer_entorno
from ingreso_directorio.adaptadores.ldap import _ConexionLdap


class TransporteEnMemoria(Transport):
    def __init__(self):
        super().__init__()
        self.enviados = []

    def capture_envelope(self, envelope):
        self.enviados.append(envelope.serialize().decode("utf-8", "replace"))


@pytest.fixture
def glitchtip():
    transporte = TransporteEnMemoria()
    sentry_sdk.init(
        dsn="https://clave-publica@glitchtip.invalid/1",
        transport=transporte,
        send_default_pii=False,
        include_local_variables=True,
        event_scrubber=EventScrubber(denylist=[*DEFAULT_DENYLIST, *CAMPOS_SENSIBLES], recursive=True),
    )
    yield transporte
    sentry_sdk.get_client().close()
    sentry_sdk.init()  # sin DSN: desactiva el SDK para el resto de la suite


def _falla_con_secretos_en_el_stack(clave, clave_servicio, servidor):
    """Variables locales con los mismos nombres que usa la librería."""
    valores = leer_entorno({"DIRECTORIO_CLAVE_SERVICIO": clave_servicio})  # noqa: F841 — debe ocultarse
    password = clave
    credentials = {"username": "fernanda.delvalle", "password": clave}
    conexion = _ConexionLdap(servidor, user="fernanda.delvalle@maipu.test", password=clave)
    raise RuntimeError(f"falla de prueba con {conexion!r}, {len(password)}, {len(credentials)}")


def test_un_error_real_no_lleva_las_claves(glitchtip):
    from ldap3 import Server

    # Armadas en tiempo de ejecución: si aparecen en el sobre, vienen de las variables, no del código.
    clave = "Clave-" + uuid.uuid4().hex
    clave_servicio = "Servicio-" + uuid.uuid4().hex
    try:
        _falla_con_secretos_en_el_stack(clave, clave_servicio, Server("dc1.maipu.test"))
    except RuntimeError:
        sentry_sdk.capture_exception()
    sentry_sdk.flush()

    sobre = "".join(glitchtip.enviados)
    assert "falla de prueba" in sobre  # el evento sí se envió, con su contexto
    assert "_falla_con_secretos_en_el_stack" in sobre
    assert clave not in sobre
    assert clave_servicio not in sobre


def test_el_repr_de_la_conexion_no_muestra_la_clave():
    from ldap3 import Server

    conexion = _ConexionLdap(Server("dc1.maipu.test"), user="u", password="no-debe-verse")
    assert "no-debe-verse" not in repr(conexion) and "no-debe-verse" not in str(conexion)
