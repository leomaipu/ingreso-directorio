"""La versión vive en cuatro lugares que release-please sube juntos: si se desalinean, falla."""

import json
import tomllib
from pathlib import Path

from ingreso_directorio import __version__

RAIZ = Path(__file__).resolve().parent.parent


def test_la_version_coincide_en_todos_lados():
    pyproject = tomllib.loads((RAIZ / "pyproject.toml").read_text())["project"]["version"]
    manifiesto = json.loads((RAIZ / ".release-please-manifest.json").read_text())["."]
    archivo = (RAIZ / "version.txt").read_text().strip()
    assert __version__ == pyproject == manifiesto == archivo


def test_release_please_sube_pyproject_e_init():
    config = json.loads((RAIZ / "release-please-config.json").read_text())
    extra = config["packages"]["."]["extra-files"]
    assert {"type": "toml", "path": "pyproject.toml", "jsonpath": "$.project.version"} in extra
    assert {"type": "generic", "path": "src/ingreso_directorio/__init__.py"} in extra
    assert "# x-release-please-version" in (RAIZ / "src/ingreso_directorio/__init__.py").read_text()


def test_la_rueda_declara_la_licencia():
    proyecto = tomllib.loads((RAIZ / "pyproject.toml").read_text())["project"]
    assert proyecto["license"] == "Apache-2.0"
    assert all((RAIZ / f).is_file() for f in proyecto["license-files"])
