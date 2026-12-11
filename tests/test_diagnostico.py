"""Diagnóstico (diagnostico.py): calibración del tope frente a las políticas del AD."""

import pytest

from ingreso_directorio.config import ConfigDirectorio
from ingreso_directorio.diagnostico import diagnosticar, revisar_contra_politicas
from ingreso_directorio.dominio import DirectorioNoDisponible, PoliticaBloqueo

from dobles import DirectorioFalso, cuenta


def politica(umbral=5, minutos=30, origen="dominio"):
    return PoliticaBloqueo(umbral=umbral, ventana_segundos=minutos * 60, origen=origen)


class TestCalibracionConElAD:
    def test_bien_calibrado(self):
        assert revisar_contra_politicas(3, 35 * 60, [politica()]) == ([], [])

    def test_tope_que_alcanza_el_umbral(self):
        problemas, _ = revisar_contra_politicas(5, 35 * 60, [politica()])
        assert problemas and "umbral" in problemas[0]

    def test_poco_margen_para_los_errores_del_funcionario(self):
        problemas, _ = revisar_contra_politicas(4, 35 * 60, [politica()])
        assert problemas and "1 intento(s) de margen" in problemas[0]

    def test_ventana_mas_corta_que_la_del_ad(self):
        problemas, _ = revisar_contra_politicas(3, 15 * 60, [politica()])
        assert problemas and "VENTANA" in problemas[0]

    def test_ventana_igual_a_la_del_ad_no_alcanza(self):
        # La de la app parte al reservar y la del AD al procesar el bind: se exige 1 min de holgura.
        problemas, _ = revisar_contra_politicas(3, 30 * 60, [politica()])
        assert problemas and "VENTANA" in problemas[0]

    def test_ad_sin_bloqueo(self):
        problemas, avisos = revisar_contra_politicas(3, 60, [politica(umbral=0, minutos=0)])
        assert not problemas and avisos

    def test_una_pso_mas_estricta_que_el_dominio_es_un_problema(self):
        # Regresión (árbitro, ronda 2): el dominio tolera 5, pero una PSO aplica 3 a un grupo.
        problemas, _ = revisar_contra_politicas(3, 35 * 60, [politica(), politica(umbral=3, origen="PSO Sensibles")])
        assert len(problemas) == 1 and "PSO Sensibles" in problemas[0]

    def test_una_pso_con_ventana_mas_larga_es_un_problema(self):
        problemas, _ = revisar_contra_politicas(
            3, 35 * 60, [politica(), politica(umbral=10, minutos=60, origen="PSO X")]
        )
        assert len(problemas) == 1 and "PSO X" in problemas[0]


class TestVariasAplicaciones:
    """El AD suma los fallos de TODAS las aplicaciones: el tope de cada una no basta por sí solo."""

    def test_dos_apps_con_tope_3_alcanzan_un_umbral_de_5(self):
        problemas, _ = revisar_contra_politicas(3, 35 * 60, [politica()], fallos_otras_aplicaciones=3)
        assert len(problemas) == 1 and "3 de esta app + 3 de otras" in problemas[0]

    def test_dos_apps_con_tope_2_dejan_poco_margen(self):
        problemas, _ = revisar_contra_politicas(2, 35 * 60, [politica()], fallos_otras_aplicaciones=2)
        assert len(problemas) == 1 and "1 intento(s) de margen" in problemas[0]

    def test_con_umbral_5_dos_apps_suman_a_lo_mas_3(self):
        assert revisar_contra_politicas(2, 35 * 60, [politica()], fallos_otras_aplicaciones=1) == ([], [])

    def test_sin_otras_apps_el_mensaje_no_las_menciona(self):
        problemas, _ = revisar_contra_politicas(5, 35 * 60, [politica()])
        assert "otras" not in problemas[0]


class DirectorioDiagnosticable(DirectorioFalso):
    def __init__(self, politicas, **kwargs):
        super().__init__(**kwargs)
        self._politicas = politicas

    def politicas_bloqueo(self):
        if self.caido:
            raise DirectorioNoDisponible("controladores inalcanzables (doble de prueba)")
        return list(self._politicas)


@pytest.fixture
def config(tmp_path):
    ca = tmp_path / "ca.pem"
    ca.write_text("-")
    return lambda **cambios: ConfigDirectorio.desde_mapa(
        {
            "SERVIDORES": ["ldaps://dc1.maipu.test"],
            "CA_ARCHIVO": str(ca),
            "USUARIO_SERVICIO": "svc",
            "PASSWORD_SERVICIO": "x",
            "BASE_BUSQUEDA": "DC=maipu,DC=test",
            "GRUPO_DN": "CN=G,DC=maipu,DC=test",
            "PSO_REVISADAS": True,
            **cambios,
        }
    )


class TestDiagnosticar:
    def test_ok_con_el_valor_de_maipu(self, config):
        # Dominio de Maipú (correo de Operaciones, 11-dic-2026): 5 intentos, ventana de 15 min.
        informe = diagnosticar(config(), DirectorioDiagnosticable([politica(umbral=5, minutos=15)]))
        assert informe.ok and informe.cuenta is None and informe.usuario_consultado is None
        assert any("FALLOS_OTRAS_APLICACIONES=0" in aviso for aviso in informe.avisos)

    def test_declarando_otras_apps_no_avisa(self, config):
        informe = diagnosticar(
            config(MAX_FALLOS_POR_CUENTA=2, FALLOS_OTRAS_APLICACIONES=1), DirectorioDiagnosticable([politica()])
        )
        assert informe.ok and not informe.avisos

    def test_sin_pso_revisadas_no_da_el_ok(self, config):
        informe = diagnosticar(config(PSO_REVISADAS=False), DirectorioDiagnosticable([politica()]))
        assert not informe.ok and "PSO" in informe.problemas[-1]

    def test_considera_las_otras_aplicaciones(self, config):
        informe = diagnosticar(config(FALLOS_OTRAS_APLICACIONES=3), DirectorioDiagnosticable([politica()]))
        assert not informe.ok

    def test_busca_la_cuenta_pedida(self, config):
        ad = DirectorioDiagnosticable([politica()], cuentas=[cuenta("fernanda.delvalle")])
        assert diagnosticar(config(), ad, "MAIPU\\Fernanda.DelValle").cuenta.usuario == "fernanda.delvalle"
        informe = diagnosticar(config(), ad, "nadie")
        assert informe.usuario_consultado == "nadie" and informe.cuenta is None

    def test_un_usuario_ilegible_no_consulta_al_directorio(self, config):
        ad = DirectorioDiagnosticable([politica()])
        assert diagnosticar(config(), ad, "a@b@c").cuenta is None and ad.busquedas == []

    def test_directorio_caido(self, config):
        with pytest.raises(DirectorioNoDisponible):
            diagnosticar(config(), DirectorioDiagnosticable([], caido=True))
