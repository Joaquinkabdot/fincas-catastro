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


def test_astillas_no_cuentan():
    # Finca de 100 x 100 m. Vecinas con el linde digitalizado casi en el mismo sitio: 5 mm
    # dentro son 0,5 m² («0,0000 ha»); 2 cm a lo largo de los 100 m ya son 2 m², pero siguen
    # siendo una astilla de 2 cm de ancho (como la de 1,12 m² que salía en Tenerife).
    finca = preparar_finca(
        "POLYGON ((500000 4450000, 500100 4450000, 500100 4450100, 500000 4450100, 500000 4450000))",
        "EPSG:25830",
    )
    parcelas = [
        _parcela_utm("ASTILLA", 500099.995, 4450000, 500200, 4450100),
        _parcela_utm("ASTILLA_LARGA", 500099.98, 4450000, 500200, 4450100),
        _parcela_utm("ESQUINA", 500098.5, 4450098.5, 500200, 4450200),  # 1,5 x 1,5 m
        _parcela_utm("TIRA", 500000, 4449000, 500100, 4450000.3),  # 30 cm: más de 10 cm
    ]
    dentro = {p.refcat: p.superficie_dentro_m2 for p in recortar_parcelas(finca, parcelas)}
    assert dentro.keys() == {"ESQUINA", "TIRA"}
    assert dentro["ESQUINA"] == pytest.approx(2.25, abs=0.01)
    assert dentro["TIRA"] == pytest.approx(30.0, abs=0.01)


def test_en_una_finca_diminuta_los_umbrales_bajan():
    # 10 x 5 m = 50 m²: los umbrales son el 1 % de la finca (0,5 m² y 3,3 cm de anchura media),
    # así que cuentan una tira de 12 cm por el lado de 5 m (0,6 m²) y otra de 8 cm por el de
    # 10 m (0,79 m²).
    finca = preparar_finca(
        "POLYGON ((500000 4450000, 500010 4450000, 500010 4450005, 500000 4450005, 500000 4450000))",
        "EPSG:25830",
    )
    parcelas = [
        _parcela_utm("LADO_CORTO", 500009.88, 4450000, 500020, 4450005),
        _parcela_utm("LADO_LARGO", 500000, 4450004.92, 500009.88, 4450010),
    ]
    dentro = {p.refcat: p.superficie_dentro_m2 for p in recortar_parcelas(finca, parcelas)}
    assert dentro["LADO_CORTO"] == pytest.approx(0.6, abs=0.01)
    assert dentro["LADO_LARGO"] == pytest.approx(0.79, abs=0.01)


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
