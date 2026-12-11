"""Normalización de lo que el funcionario escribe en "Usuario" (dominio.UsuarioIngresado)."""

import pytest

from ingreso_directorio.dominio import LARGO_MAXIMO_USUARIO, FormaUsuario, UsuarioIngresado


@pytest.mark.parametrize(
    ("texto", "forma", "valor"),
    [
        ("fernanda.delvalle", FormaUsuario.CUENTA, "fernanda.delvalle"),
        ("  Fernanda.DelValle  ", FormaUsuario.CUENTA, "fernanda.delvalle"),
        ("MAIPU\\fernanda.delvalle", FormaUsuario.CUENTA, "fernanda.delvalle"),
        ("maipu.cl\\FDV", FormaUsuario.CUENTA, "fdv"),
        ("Fernanda.DelValle@Maipu.cl", FormaUsuario.UPN, "fernanda.delvalle@maipu.cl"),
        ("ñandú", FormaUsuario.CUENTA, "ñandú"),
    ],
)
def test_formas_aceptadas(texto, forma, valor):
    assert UsuarioIngresado.desde_texto(texto) == UsuarioIngresado(forma, valor)


@pytest.mark.parametrize(
    "texto",
    [
        None,
        123,
        "",
        "   ",
        "MAIPU\\",
        "@maipu.cl",
        "fernanda@",
        "a@b@c",
        "MAIPU\\a@b",
        "fernanda\x00admin",  # byte nulo
        "fernanda\u200b",  # espacio de ancho cero (invisible)
        "fer\nnanda",
        "x" * (LARGO_MAXIMO_USUARIO + 1),
    ],
)
def test_textos_rechazados(texto):
    assert UsuarioIngresado.desde_texto(texto) is None


def test_mayusculas_y_dominio_netbios_dan_el_mismo_usuario():
    variantes = {"fernanda", "FERNANDA", "MAIPU\\Fernanda", " fernanda "}
    assert {UsuarioIngresado.desde_texto(v) for v in variantes} == {UsuarioIngresado(FormaUsuario.CUENTA, "fernanda")}


def test_formas_unicode_equivalentes_son_el_mismo_usuario():
    # "é" precompuesta (NFC) y "e" + acento combinado (NFD) se ven iguales: deben contar igual.
    assert UsuarioIngresado.desde_texto("jos\u00e9") == UsuarioIngresado.desde_texto("jose\u0301")
