import pytest

from fincas.errores import EntradaNoValida
from fincas.geometria import explicar_motivo_geos, leer_wkt, motivo_no_valida

from .utiles import DUDOSA_WKT, PINAREJOS_WKT


def test_lee_un_poligono_valido():
    geometria = leer_wkt(PINAREJOS_WKT)
    assert geometria.geom_type == "Polygon"
    assert geometria.area == pytest.approx(136_000.0)
    assert motivo_no_valida(geometria) is None


def test_acepta_multipoligonos():
    geometria = leer_wkt("MULTIPOLYGON (((0 0, 1 0, 1 1, 0 0)), ((5 5, 6 5, 6 6, 5 5)))")
    assert geometria.geom_type == "MultiPolygon"


@pytest.mark.parametrize(
    ("wkt", "esperado"),
    [
        (None, "Falta la geometría"),
        ("   ", "Falta la geometría"),
        ("esto no es WKT", "No entendemos la geometría"),
        ("POLYGON EMPTY", "vacía"),
        ("POINT (578000 4456000)", "has enviado un punto"),
        ("LINESTRING (0 0, 1 1)", "has enviado una línea"),
        ("POLYGON ((0 0, 1 0, 1 1, 0 1))", "no está cerrado"),
        ("SRID=23030;POLYGON ((0 0, 1 0, 1 1, 0 0))", "SRID"),
        ("POLYGON ((0 0, 1 0, nan 1, 0 0))", "no son números"),
    ],
)
@pytest.mark.filterwarnings("ignore:invalid value encountered:RuntimeWarning")
def test_rechaza_entradas_que_no_son_un_poligono(wkt, esperado):
    with pytest.raises(EntradaNoValida, match=esperado):
        leer_wkt(wkt)


def test_la_finca_dudosa_se_cruza_consigo_misma_y_no_se_repara():
    geometria = leer_wkt(DUDOSA_WKT)
    motivo = motivo_no_valida(geometria)
    assert motivo is not None
    assert "se cruza consigo mismo" in motivo
    assert "(578150, 4456150)" in motivo
    assert "No la corregimos" in motivo
    # Sin reparar, sus dos lóbulos se anulan: el área «ingenua» no sirve para nada.
    assert geometria.area == 0


def test_otros_motivos_de_geos_se_traducen():
    assert "un hueco queda fuera" in explicar_motivo_geos("Hole lies outside shell[1 2]")
    assert "(1.5, 2)" in explicar_motivo_geos("Ring Self-intersection[1.5 2.0]")
    assert "Algo raro" in explicar_motivo_geos("Algo raro")


def test_hueco_fuera_del_contorno():
    geometria = leer_wkt("POLYGON ((0 0, 10 0, 10 10, 0 10, 0 0), (20 20, 21 20, 21 21, 20 20))")
    assert "un hueco queda fuera" in motivo_no_valida(geometria)
