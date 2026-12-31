"""Piso de seguridad de Django: el extra `[django]` no debe aceptar una versión vulnerable.

No protege a quien instala la rueda sin el extra: esa aplicación fija su propia versión de Django.
"""

from importlib.metadata import requires

import django
from packaging.requirements import Requirement

ULTIMA_VULNERABLE = "6.1.3"  # CVE-2026-132092 (inyección SQL), corregido en 6.1.4
PRIMERA_SEGURA = "6.1.4"


def test_el_extra_django_rechaza_versiones_vulnerables():
    [requisito] = [
        r for r in map(Requirement, requires("ingreso-directorio") or []) if r.name.lower() == "django" and r.marker
    ]

    assert ULTIMA_VULNERABLE not in requisito.specifier
    assert PRIMERA_SEGURA in requisito.specifier


def test_se_prueba_con_una_version_segura():
    assert django.VERSION[:3] >= (6, 1, 4)
