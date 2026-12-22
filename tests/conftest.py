import logging

import pytest
from django.conf import settings as django_settings

from ingreso_directorio.django import backend as modulo_backend

from dobles import AXES, DIRECTORIO, LOCAL, DirectorioFalso, cuenta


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


@pytest.fixture
def ad():
    return DirectorioFalso([cuenta("fernanda.delvalle")])


@pytest.fixture
def con_directorio(settings, monkeypatch, ad, tmp_path):
    """La composición REAL (config_actual, caché de Django, CuentasDjango); solo el adaptador LDAP se
    reemplaza por el directorio en memoria."""
    ca = tmp_path / "ca.pem"
    ca.write_text("-")
    settings.INGRESO_DIRECTORIO = {
        **django_settings.INGRESO_DIRECTORIO,
        "HABILITADO": True,
        "SERVIDORES": ("ldaps://dc1.maipu.test",),
        "CA_ARCHIVO": str(ca),
        "USUARIO_SERVICIO": "svc",
        "PASSWORD_SERVICIO": "x",
        "BASE_BUSQUEDA": "DC=maipu,DC=test",
        "GRUPO_DN": "CN=g,DC=maipu,DC=test",
    }
    settings.AUTHENTICATION_BACKENDS = [AXES, DIRECTORIO, LOCAL]
    monkeypatch.setattr(modulo_backend, "construir_directorio", lambda config: ad)
    return ad
