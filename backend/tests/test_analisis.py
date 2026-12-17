import pytest
import shapely

from fincas.analisis import capa_desde_respuesta, preparar_finca, recortar_parcelas
from fincas.catastro import ParcelaCatastro, RespuestaCatastro, interpretar_respuesta
from fincas.errores import EntradaNoValida
from fincas.proyecciones import desde_utm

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


def _parcela_utm(refcat: str, minx: float, miny: float, maxx: float, maxy: float):
    """Parcela dibujada en ETRS89 / UTM 30N y pasada a grados, como la daría el Catastro."""
    return ParcelaCatastro(refcat, None, desde_utm(shapely.box(minx, miny, maxx, maxy), 30))


def test_astillas_de_menos_de_un_metro_cuadrado_no_cuentan():
    # Finca de 100 x 100 m. Una vecina cuyo linde está digitalizado 5 mm dentro comparte
    # 0,5 m² («0,0000 ha»): es una astilla, no un trozo de parcela. Con 2 cm ya son 2 m².
    finca = preparar_finca(
        "POLYGON ((500000 4450000, 500100 4450000, 500100 4450100, 500000 4450100, 500000 4450000))",
        "EPSG:25830",
    )
    astilla = _parcela_utm("ASTILLA", 500099.995, 4450000, 500200, 4450100)
    trozo = _parcela_utm("TROZO", 500099.98, 4450000, 500200, 4450100)
    (dentro,) = recortar_parcelas(finca, [astilla, trozo])
    assert dentro.refcat == "TROZO"
    assert dentro.superficie_dentro_m2 == pytest.approx(2.0, abs=0.01)


def test_en_una_finca_diminuta_el_umbral_baja():
    # 10 x 5 m = 50 m²: el umbral es el 1 % (0,5 m²), así que 0,6 m² sí cuentan.
    finca = preparar_finca(
        "POLYGON ((500000 4450000, 500010 4450000, 500010 4450005, 500000 4450005, 500000 4450000))",
        "EPSG:25830",
    )
    (dentro,) = recortar_parcelas(finca, [_parcela_utm("P", 500009.88, 4450000, 500020, 4450005)])
    assert dentro.superficie_dentro_m2 == pytest.approx(0.6, abs=0.01)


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
