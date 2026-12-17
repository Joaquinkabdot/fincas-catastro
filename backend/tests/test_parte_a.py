"""La Parte A: formato exacto de resultados.json y que se puede reproducir sin red."""

import json
import shutil

import pytest

from fincas import parte_a
from fincas.analisis import superficie_parcela_m2
from fincas.catastro import interpretar_respuesta

from .utiles import RAIZ_REPO, fixture

RESULTADOS = RAIZ_REPO / "resultados.json"
DETALLE = RAIZ_REPO / "datos" / "parte_a_detalle.json"


def _iguales(a, b, tolerancia: float = 0.011) -> bool:
    """Compara JSON admitiendo diferencias de redondeo en los números (otra plataforma)."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_iguales(a[k], b[k], tolerancia) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(
            _iguales(x, y, tolerancia) for x, y in zip(a, b, strict=True)
        )
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(a - b) <= tolerancia
    return a == b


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
    # Las cifras que cita RESULTADOS.md salen de este fichero: también tiene que reproducirse.
    assert _iguales(
        json.loads((datos / "parte_a_detalle.json").read_text(encoding="utf-8")),
        json.loads(DETALLE.read_text(encoding="utf-8")),
    )


def test_el_redondeo_de_las_coordenadas_explica_la_diferencia_con_el_catastro():
    parcela = interpretar_respuesta(200, fixture("refcat_27023A14100219.xml")).parcelas[0]
    superficie, huso = superficie_parcela_m2(parcela)
    ruido = parte_a.ruido_por_redondeo_m2(parcela.geometria, huso)
    # 86 vértices publicados con 6 decimales: unos 3 m² de incertidumbre en 1,8 ha.
    assert 2.0 < ruido < 3.5
    assert abs(superficie - parcela.superficie_catastro_m2) < 2 * ruido
    assert parte_a.ruido_por_redondeo_m2(parcela.geometria, huso) == ruido  # semilla fija
