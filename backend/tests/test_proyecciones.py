import math
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
import shapely
from pyproj import Transformer
from pyproj.transformer import TransformerGroup
from shapely import wkt

from fincas.errores import EntradaNoValida
from fincas.proyecciones import (
    MENSAJE_SIN_CRS,
    a_utm,
    huso_utm,
    leer_crs,
    nombre_transformacion,
    pasar_a_etrs89,
    superficie_geodesica_m2,
    transformar,
)

from .utiles import PINAREJOS_WKT

#: Un cuadrado de 300 m en Tenerife, con coordenadas UTM del huso 28.
CUADRADO_TENERIFE = shapely.box(363_000, 3_147_000, 363_300, 3_147_300)


def _reproyectar(geometria, desde: str, hacia: str):
    return transformar(geometria, Transformer.from_crs(desde, hacia, always_xy=True))


@pytest.mark.parametrize("texto", [None, "", "   "])
def test_sin_crs_se_rechaza_sin_suponer_ninguno(texto):
    with pytest.raises(EntradaNoValida) as error:
        leer_crs(texto)
    assert str(error.value) == MENSAJE_SIN_CRS


@pytest.mark.parametrize(
    "texto", ["EPSG:23030", "epsg:23030", "23030", "urn:ogc:def:crs:EPSG::23030"]
)
def test_formas_de_indicar_el_crs(texto):
    assert leer_crs(texto).to_epsg() == 23030


@pytest.mark.parametrize("texto", ["EPSG:999999", "no es un crs", "EPSG:4978"])
def test_crs_desconocido_o_que_no_sirve(texto):
    with pytest.raises(EntradaNoValida):
        leer_crs(texto)


def test_ed50_a_etrs89_usa_la_rejilla_del_ign():
    _geometria, transformacion = pasar_a_etrs89(wkt.loads(PINAREJOS_WKT), leer_crs("EPSG:23030"))
    # El mismo nombre con cualquier versión de PROJ: sin lo que añade por el orden de los ejes.
    assert transformacion.descripcion == "Inverse of UTM zone 30N + ED50 to ETRS89 (12)"
    assert transformacion.precision_m == pytest.approx(0.2)
    assert transformacion.mejor_posible is True


@pytest.mark.parametrize(
    "texto",
    [
        # pyproj 3.8 (Python 3.12 o posterior)
        "Inverse of UTM zone 30N + ED50 to ETRS89 (12) (with axis order normalized for visualization)",
        # pyproj 3.7 (Python 3.11)
        "Inverse of UTM zone 30N + ED50 to ETRS89 (12) + axis order change (2D)",
        "axis order change (2D) + Inverse of UTM zone 30N + ED50 to ETRS89 (12)",
        "Inverse of UTM zone 30N + ED50 to ETRS89 (12)",
    ],
)
def test_el_nombre_de_la_transformacion_no_depende_de_la_version_de_proj(texto):
    transformer = SimpleNamespace(description=texto)
    assert nombre_transformacion(transformer) == "Inverse of UTM zone 30N + ED50 to ETRS89 (12)"


def test_si_solo_se_cambia_el_orden_de_los_ejes_el_nombre_se_queda():
    transformer = SimpleNamespace(description="axis order change (2D)")
    assert nombre_transformacion(transformer) == "axis order change (2D)"


def test_sin_area_de_interes_la_primera_candidata_no_es_la_de_espana():
    """Por qué se pasa área de interés: si no, PROJ propone primero la transformación de Francia."""
    grupo = TransformerGroup("EPSG:23030", "EPSG:25830", always_xy=True)
    assert "Spain" not in grupo.transformers[0].area_of_use.name


def test_desplazamiento_ed50_etrs89_de_unos_235_m():
    original = wkt.loads(PINAREJOS_WKT)
    etrs89, _ = pasar_a_etrs89(original, leer_crs("EPSG:23030"), densificar_m=None)
    utm = a_utm(etrs89, 30)
    for antes, despues in zip(
        shapely.get_coordinates(original), shapely.get_coordinates(utm), strict=True
    ):
        assert math.dist(antes, despues) == pytest.approx(235.4, abs=0.2)


def test_superficie_de_los_pinarejos_en_utm_y_geodesica():
    etrs89, _ = pasar_a_etrs89(wkt.loads(PINAREJOS_WKT), leer_crs("EPSG:23030"))
    utm = a_utm(etrs89, huso_utm(etrs89.centroid.x))
    assert utm.area == pytest.approx(136_000.6, abs=0.5)
    geodesica = superficie_geodesica_m2(etrs89)
    # A 78 km del meridiano central, el factor de escala UTM (~0,99967) hace que el plano
    # mida un 0,065 % menos que el elipsoide.
    assert (geodesica - utm.area) / utm.area == pytest.approx(0.00065, abs=0.00005)


@pytest.mark.parametrize(
    ("longitud", "huso"),
    [
        (-2.08, 30),
        (-7.62, 29),
        (-16.39, 28),
        (-18.1, 28),
        (2.17, 31),
        (4.2, 31),
        (-3.0, 30),
        (-6.0, 30),
    ],
)
def test_huso_utm_del_terreno(longitud, huso):
    assert huso_utm(longitud) == huso


def test_grados_en_orden_longitud_latitud():
    # El mismo cuadrado de ~100 m en ETRS89 geográfico (x = longitud, y = latitud).
    cuadrado = shapely.box(-2.085, 40.249, -2.0838, 40.2499)
    etrs89, transformacion = pasar_a_etrs89(cuadrado, leer_crs("EPSG:4258"))
    assert etrs89.equals_exact(cuadrado, 1e-9) or shapely.equals(etrs89, cuadrado)
    assert transformacion.precision_m == 0.0


def test_sin_cambio_de_datum_la_transformacion_es_exacta():
    # ETRS89 / UTM 30N -> ETRS89: solo se deshace la proyección.
    _geometria, transformacion = pasar_a_etrs89(wkt.loads(PINAREJOS_WKT), leer_crs("EPSG:25830"))
    assert transformacion.precision_m == 0.0
    assert transformacion.mejor_posible is True


def test_latitud_y_longitud_al_reves_se_explica():
    al_reves = shapely.box(40.249, -2.085, 40.2499, -2.0838)
    with pytest.raises(
        EntradaNoValida, match=r"orden latitud, longitud: en WKT va primero la longitud"
    ):
        pasar_a_etrs89(al_reves, leer_crs("EPSG:4258"))


def test_norte_y_este_al_reves_se_explica():
    original = wkt.loads(PINAREJOS_WKT)
    al_reves = shapely.transform(original, lambda xy: xy[:, ::-1])
    with pytest.raises(EntradaNoValida, match=r"orden norte, este: en WKT va primero el este"):
        pasar_a_etrs89(al_reves, leer_crs("EPSG:23030"))


def test_grados_fuera_de_espana_sin_ejes_al_reves():
    paris = shapely.box(2.34, 48.85, 2.35, 48.86)
    with pytest.raises(EntradaNoValida, match=r"fuera de España.*longitud y después latitud"):
        pasar_a_etrs89(paris, leer_crs("EPSG:4326"))


def test_metros_declarados_como_grados():
    with pytest.raises(EntradaNoValida, match="no parecen grados"):
        pasar_a_etrs89(wkt.loads(PINAREJOS_WKT), leer_crs("EPSG:4258"))


def test_huso_equivocado_cae_fuera_de_espana():
    # Coordenadas del huso 30 declaradas en el huso 28: acaban en el Atlántico.
    with pytest.raises(EntradaNoValida, match="fuera de España"):
        pasar_a_etrs89(wkt.loads(PINAREJOS_WKT), leer_crs("EPSG:25828"))


@pytest.mark.parametrize(
    ("crs", "precision", "texto"),
    [
        ("EPSG:4083", 0.0, "UTM zone 28N"),  # REGCAN95 / UTM 28N, el sistema oficial en Canarias
        ("EPSG:25828", 1.0, "se toma como REGCAN95"),  # ETRS89 / UTM 28N
        ("EPSG:32628", 1.0, "REGCAN95 to WGS 84"),  # WGS 84 / UTM 28N
    ],
)
def test_canarias_en_regcan95_etrs89_o_wgs84(crs, precision, texto):
    referencia, _ = pasar_a_etrs89(CUADRADO_TENERIFE, leer_crs("EPSG:4083"))
    etrs89, transformacion = pasar_a_etrs89(CUADRADO_TENERIFE, leer_crs(crs))
    assert transformacion.precision_m == precision
    assert texto in transformacion.descripcion
    # Ninguno de los tres mueve la finca: son el mismo sistema a efectos cartográficos.
    assert etrs89.equals_exact(referencia, 1e-9)
    assert huso_utm(etrs89.centroid.x) == 28
    assert a_utm(etrs89, 28).area == pytest.approx(90_000, abs=0.01)


@pytest.mark.parametrize("crs", ["EPSG:4081", "EPSG:4258", "EPSG:4326"])
def test_canarias_en_grados(crs):
    # Sin tratar Canarias aparte, EPSG:4258 se rechazaba y EPSG:4326 pasaba por la
    # transformación de Estonia (EST92): ETRS89 no está definido en Canarias.
    grados = _reproyectar(CUADRADO_TENERIFE, "EPSG:4083", "EPSG:4081")
    etrs89, transformacion = pasar_a_etrs89(grados, leer_crs(crs))
    assert "REGCAN95" in transformacion.descripcion
    assert etrs89.equals_exact(shapely.segmentize(grados, 50 / 111_000), 1e-9)
    assert a_utm(etrs89, 28).area == pytest.approx(90_000, abs=0.01)


def test_ed50_no_existe_en_canarias():
    with pytest.raises(EntradaNoValida, match="para Canarias"):
        pasar_a_etrs89(CUADRADO_TENERIFE, leer_crs("EPSG:23028"))


def test_regcan95_no_vale_en_la_peninsula():
    grados = _reproyectar(wkt.loads(PINAREJOS_WKT), "EPSG:25830", "EPSG:4258")
    with pytest.raises(EntradaNoValida, match="No conocemos una transformación fiable"):
        pasar_a_etrs89(grados, leer_crs("EPSG:4081"))


@pytest.mark.filterwarnings("ignore:Best transformation is not available")
def test_en_cataluna_ed50_usa_la_transformacion_del_icgc():
    # La del ICGC (EPSG:5166, 0,05 m) solo está definida de ED50 / UTM 31N a ETRS89 / UTM 31N:
    # hacia ETRS89 en grados lo mejor disponible sería la rejilla del IGN (0,2 m).
    cuadrado = shapely.box(485_000, 4_650_000, 485_300, 4_650_300)  # Girona, ED50 / UTM 31N
    etrs89, transformacion = pasar_a_etrs89(cuadrado, leer_crs("EPSG:23031"), densificar_m=None)
    assert transformacion.descripcion.startswith("ED50 / UTM zone 31N to ETRS89 / UTM zone 31N (1)")
    assert transformacion.precision_m == pytest.approx(0.05)
    assert transformacion.mejor_posible is True
    assert transformacion.no_disponible is None
    icgc = Transformer.from_pipeline("urn:ogc:def:coordinateOperation:EPSG::5166")
    assert a_utm(etrs89, 31).equals_exact(transformar(cuadrado, icgc), 0.001)


def test_varios_hilos_a_la_vez_usan_siempre_la_rejilla():
    """Sin el cerrojo, con 8 hilos PROJ fallaba 1 de cada 5 veces al leer la rejilla: unas
    daba error y otras se pasaba sin avisar a una transformación de 1,5 m."""

    def una(_):
        geometria = wkt.loads(PINAREJOS_WKT)
        return pasar_a_etrs89(geometria, leer_crs("EPSG:23030"))[1].descripcion

    for _ in range(5):
        with ThreadPoolExecutor(max_workers=8) as hilos:
            descripciones = list(hilos.map(una, range(8)))
        assert all("ED50 to ETRS89 (12)" in d for d in descripciones), descripciones


@pytest.mark.parametrize("crs", ["EPSG:4326", "EPSG:3857"])
def test_wgs84_y_web_mercator_tambien_valen(crs):
    cuadrado = shapely.box(-2.085, 40.249, -2.0838, 40.2499)
    entrada = _reproyectar(cuadrado, "EPSG:4326", crs)
    etrs89, transformacion = pasar_a_etrs89(entrada, leer_crs(crs))
    assert etrs89.distance(cuadrado) < 1e-5
    assert transformacion.precision_m == pytest.approx(1.0)


def test_superficie_geodesica_resta_huecos_sea_cual_sea_el_sentido():
    exterior = [(-2.09, 40.24), (-2.08, 40.24), (-2.08, 40.25), (-2.09, 40.25), (-2.09, 40.24)]
    hueco = [
        (-2.087, 40.243),
        (-2.083, 40.243),
        (-2.083, 40.247),
        (-2.087, 40.247),
        (-2.087, 40.243),
    ]
    con_hueco = shapely.Polygon(exterior, [hueco])
    sin_hueco = shapely.Polygon(exterior)
    solo_hueco = shapely.Polygon(hueco)
    girado = shapely.Polygon(exterior[::-1], [hueco[::-1]])
    esperado = superficie_geodesica_m2(sin_hueco) - superficie_geodesica_m2(solo_hueco)
    assert superficie_geodesica_m2(con_hueco) == pytest.approx(esperado)
    assert superficie_geodesica_m2(girado) == pytest.approx(esperado)
