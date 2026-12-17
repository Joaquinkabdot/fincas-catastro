import pytest
import shapely

from fincas.analisis import capa_desde_respuesta, preparar_finca, recortar_parcelas
from fincas.catastro import ParcelaCatastro, RespuestaCatastro, interpretar_respuesta
from fincas.errores import EntradaNoValida

from .utiles import DUDOSA_WKT, PINAREJOS_WKT, REFCATS_PINAREJOS, fixture


@pytest.fixture(scope="module")
def pinarejos():
    return preparar_finca(PINAREJOS_WKT, "EPSG:23030")


def test_superficie_de_los_pinarejos(pinarejos):
    assert pinarejos.huso == 30
    assert pinarejos.superficie_ha == pytest.approx(13.6001, abs=0.0001)
    assert pinarejos.crs_nombre == "EPSG:23030"


def test_recorte_con_el_poligono_exacto_no_con_el_rectangulo(pinarejos):
    respuesta = interpretar_respuesta(200, fixture("pinarejos_bbox.xml"))
    parcelas = recortar_parcelas(pinarejos, respuesta.parcelas)
    # 19 parcelas tocan el rectángulo, pero solo 14 tocan la L.
    assert {p.refcat for p in parcelas} == REFCATS_PINAREJOS
    assert sum(p.pct_finca for p in parcelas) == pytest.approx(100.0, abs=1e-6)
    assert sum(p.superficie_dentro_m2 for p in parcelas) == pytest.approx(
        pinarejos.superficie_m2, abs=0.01
    )
    for p in parcelas:
        assert 0 < p.pct_parcela <= 100 + 1e-9
        assert p.geometria_dentro.geom_type in ("Polygon", "MultiPolygon")
    assert [p.superficie_dentro_m2 for p in parcelas] == sorted(
        (p.superficie_dentro_m2 for p in parcelas), reverse=True
    )


def test_parcela_entera_dentro_da_100_por_cien_de_parcela(pinarejos):
    parcelas = recortar_parcelas(
        pinarejos, interpretar_respuesta(200, fixture("pinarejos_bbox.xml")).parcelas
    )
    enteras = {p.refcat for p in parcelas if p.pct_parcela == pytest.approx(100, abs=1e-6)}
    assert enteras == {"16255A50900042", "16255A50900043"}


def test_parcelas_que_solo_tocan_el_linde_no_cuentan(pinarejos):
    _minx, miny, maxx, maxy = pinarejos.geometria_etrs89.bounds
    vecina = ParcelaCatastro("VECINA", 1.0, shapely.box(maxx, miny, maxx + 0.001, maxy))
    assert recortar_parcelas(pinarejos, [vecina]) == []
    capa = capa_desde_respuesta(pinarejos, RespuestaCatastro("ok", (vecina,)))
    assert capa.estado == "vacio"
    assert "ninguna cae dentro" in capa.motivo


@pytest.mark.parametrize("estado", ["vacio", "fallida"])
def test_capa_sin_datos_no_tiene_parcelas(pinarejos, estado):
    capa = capa_desde_respuesta(pinarejos, RespuestaCatastro(estado, motivo="lo que sea"))
    assert capa.estado == estado
    assert capa.parcelas == ()
    assert capa.suma_pct_finca is None


def test_finca_dudosa_se_rechaza_con_los_dos_motivos():
    with pytest.raises(EntradaNoValida) as error:
        preparar_finca(DUDOSA_WKT, None)
    assert len(error.value.motivos) == 2
    assert "sistema de coordenadas" in error.value.motivos[0]
    assert "se cruza consigo mismo" in error.value.motivos[1]


def test_finca_dudosa_con_crs_sigue_rechazada():
    with pytest.raises(EntradaNoValida, match="se cruza consigo mismo"):
        preparar_finca(DUDOSA_WKT, "EPSG:23030")


def test_multipoligono_suma_sus_partes():
    dos = (
        "MULTIPOLYGON (((577778.48 4455865.50, 577878.48 4455865.50, 577878.48 4455965.50, "
        "577778.48 4455965.50, 577778.48 4455865.50)), ((578000 4456000, 578100 4456000, "
        "578100 4456100, 578000 4456100, 578000 4456000)))"
    )
    finca = preparar_finca(dos, "EPSG:23030")
    assert finca.superficie_m2 == pytest.approx(20_000, abs=1)
