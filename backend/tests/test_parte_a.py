"""La Parte A: formato exacto de resultados.json y que se puede reproducir sin red."""

import json
import shutil

import pytest

from fincas import parte_a

from .utiles import RAIZ_REPO

RESULTADOS = RAIZ_REPO / "resultados.json"


@pytest.fixture(scope="module")
def resultados() -> dict:
    return json.loads(RESULTADOS.read_text(encoding="utf-8"))


def test_formato_exacto_del_enunciado(resultados):
    assert list(resultados) == ["superficie_ha", "parcelas", "otras_parcelas", "finca_dudosa"]
    assert isinstance(resultados["superficie_ha"], float)
    for parcela in resultados["parcelas"]:
        assert list(parcela) == ["refcat", "ha_dentro", "pct_finca", "pct_parcela"]
        assert isinstance(parcela["refcat"], str)
        assert all(isinstance(parcela[k], float) for k in ("ha_dentro", "pct_finca", "pct_parcela"))
    assert list(resultados["otras_parcelas"]) == ["27023A14100219", "38043A01700438"]
    for valores in resultados["otras_parcelas"].values():
        assert list(valores) == ["superficie_calculada_m2", "superficie_catastro_m2"]
        assert all(isinstance(v, float) for v in valores.values())
    dudosa = resultados["finca_dudosa"]
    assert list(dudosa) == ["aceptada", "superficie_ha", "motivo"]
    assert dudosa["aceptada"] is False and dudosa["superficie_ha"] is None and dudosa["motivo"]


def test_las_sumas_cuadran(resultados):
    suma_pct = sum(p["pct_finca"] for p in resultados["parcelas"])
    suma_ha = sum(p["ha_dentro"] for p in resultados["parcelas"])
    # Cada valor va redondeado a 4 decimales: la suma puede bailar en la última cifra.
    assert suma_pct == pytest.approx(100, abs=0.001)
    assert suma_ha == pytest.approx(resultados["superficie_ha"], abs=0.001)


def test_se_reproduce_sin_red_con_las_respuestas_guardadas(tmp_path):
    datos = tmp_path / "datos"
    shutil.copytree(RAIZ_REPO / "datos" / "catastro", datos / "catastro")
    salida = tmp_path / "resultados.json"
    assert parte_a.main(["--sin-red", "--datos", str(datos), "--salida", str(salida)]) == 0
    assert json.loads(salida.read_text(encoding="utf-8")) == json.loads(
        RESULTADOS.read_text(encoding="utf-8")
    )
