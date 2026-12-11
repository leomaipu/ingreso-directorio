import logging

import pytest


@pytest.fixture
def registro(caplog):
    """caplog escuchando el logger de la librería (las apps suelen dejarlo sin propagar a la raíz)."""
    logger = logging.getLogger("ingreso_directorio")
    nivel_anterior = logger.level
    logger.addHandler(caplog.handler)
    logger.setLevel(logging.DEBUG)
    yield caplog
    logger.removeHandler(caplog.handler)
    logger.setLevel(nivel_anterior)


@pytest.fixture(autouse=True)
def cache_limpia():
    """Cada prueba parte sin contadores del tope ni bloqueos de axes."""
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()
