"""Validación de DIRECTORIO_* (config.ConfigDirectorio)."""

import pytest

from ingreso_directorio.config import ConfigDirectorio
from ingreso_directorio.dominio import ConfiguracionInvalida


@pytest.fixture
def ca(tmp_path):
    archivo = tmp_path / "ca.pem"
    archivo.write_text("-----BEGIN CERTIFICATE-----\n")
    return str(archivo)


@pytest.fixture
def valores(ca):
    return {
        "SERVIDORES": ["ldaps://dc1.maipu.test", "ldaps://dc2.maipu.test:636"],
        "CA_ARCHIVO": ca,
        "USUARIO_SERVICIO": "svc-reservas@maipu.test",
        "PASSWORD_SERVICIO": "secreto-de-servicio",
        "BASE_BUSQUEDA": "DC=maipu,DC=test",
        "GRUPO_DN": "CN=Reservas-Panel,CN=Users,DC=maipu,DC=test",
        "GRUPOS_ANIDADOS": True,
        "ATRIBUTO_CUENTA": "sAMAccountName",
        "ATRIBUTO_UPN": "userPrincipalName",
        "TIMEOUT_SEGUNDOS": 5.0,
        "MAX_FALLOS_POR_CUENTA": 3,
        "VENTANA_FALLOS_MINUTOS": 30,
    }


@pytest.mark.parametrize(
    "servidor",
    ["ldaps://dc1.maipu.test:3269", "ldaps://MAIPUDC", "ldaps://192.0.2.11", "ldaps://[fd00::11]:636"],
)
def test_servidores_validos(valores, servidor):
    valores["SERVIDORES"] = [servidor]
    assert ConfigDirectorio.desde_mapa(valores).servidores == (servidor,)


def test_configuracion_valida(valores):
    config = ConfigDirectorio.desde_mapa(valores)
    assert config.servidores == ("ldaps://dc1.maipu.test", "ldaps://dc2.maipu.test:636")
    assert config.ventana_fallos_segundos == 30 * 60


def test_el_repr_no_muestra_la_clave_de_servicio(valores):
    config = ConfigDirectorio.desde_mapa(valores)
    assert "secreto-de-servicio" not in repr(config)
    assert "secreto-de-servicio" not in str(config)


@pytest.mark.parametrize(
    "servidor",
    [
        "ldap://dc1.maipu.test",  # sin TLS: la clave viajaría en claro
        "dc1.maipu.test",
        "https://dc1.maipu.test",
        "ldaps://",
        "ldaps://dc1.maipu.test/DC=maipu",
        # Regresión (árbitro, MEDIA 5): pasaban la validación y daban 500 en cada login.
        "ldaps://dc1.maipu.test:abc",
        "ldaps://dc1.maipu.test:99999",
        "ldaps://dc1.maipu.test:0",
        "ldaps://usuario:secreto@dc1.maipu.test",
        "ldaps://dc1.maipu.test?x=1",
        "ldaps://dc1.maipu.test#f",
        # Regresión (árbitro, ronda 2): urlsplit acepta el espacio; ldap3 recién falla al conectarse.
        "ldaps:// dc1.maipu.test",
        "ldaps://dc1 .maipu.test",
        "ldaps://dc1_x.maipu.test",
        "ldaps://-dc1.maipu.test",
    ],
)
def test_solo_se_aceptan_servidores_ldaps(valores, servidor):
    valores["SERVIDORES"] = [servidor]
    with pytest.raises(ConfiguracionInvalida, match="ldaps://") as error:
        ConfigDirectorio.desde_mapa(valores)
    assert "secreto" not in str(error.value)  # la URL no se repite en el mensaje


def test_ca_inexistente(valores, tmp_path):
    valores["CA_ARCHIVO"] = str(tmp_path / "no-existe.pem")
    with pytest.raises(ConfiguracionInvalida, match="CA_ARCHIVO"):
        ConfigDirectorio.desde_mapa(valores)


@pytest.mark.parametrize("atributo", ["sAMAccountName)(objectClass=*", "", "1abc", "uid=x"])
def test_atributos_que_alterarian_el_filtro(valores, atributo):
    valores["ATRIBUTO_CUENTA"] = atributo
    with pytest.raises(ConfiguracionInvalida, match="ATRIBUTO_CUENTA"):
        ConfigDirectorio.desde_mapa(valores)


def test_reporta_todos_los_problemas_juntos(valores):
    for clave in ("USUARIO_SERVICIO", "PASSWORD_SERVICIO", "BASE_BUSQUEDA", "GRUPO_DN"):
        valores[clave] = ""
    valores["SERVIDORES"] = []
    with pytest.raises(ConfiguracionInvalida) as error:
        ConfigDirectorio.desde_mapa(valores)
    for nombre in ("SERVIDORES", "USUARIO_SERVICIO", "CLAVE_SERVICIO", "BASE_BUSQUEDA", "GRUPO_DN"):
        assert nombre in str(error.value)
    # El mensaje de error tampoco debe filtrar secretos.
    assert "secreto" not in str(error.value)


@pytest.mark.parametrize(
    ("clave", "valor"),
    [
        ("TIMEOUT_SEGUNDOS", 0),
        ("TIMEOUT_SEGUNDOS", 120),
        ("MAX_FALLOS_POR_CUENTA", 0),
        ("VENTANA_FALLOS_MINUTOS", 0),
    ],
)
def test_limites_numericos(valores, clave, valor):
    valores[clave] = valor
    with pytest.raises(ConfiguracionInvalida):
        ConfigDirectorio.desde_mapa(valores)
