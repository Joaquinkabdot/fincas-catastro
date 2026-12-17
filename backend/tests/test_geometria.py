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
        # Con NaN en el vértice de cierre GEOS diría «no está cerrado», que no es el motivo.
        ("POLYGON ((nan 0, 1 0, 1 1, nan 0))", "no son números"),
        ("POLYGON ((0 0, 1 0, 1 -inf, 0 0))", "no son números"),
        ("POLYGON ((0 0, 1e400 0, 1 1, 0 0))", "no son números"),
        # Partes vacías: GEOS las da por válidas, pero densificarlas tumbaba el proceso.
        ("MULTIPOLYGON (EMPTY, ((0 0, 1 0, 1 1, 0 0)))", "vacío"),
        ("POLYGON ((0 0, 10 0, 10 10, 0 0), EMPTY)", "vacío"),
        ("MULTIPOLYGON (((0 0, 1 0, 1 1, 0 0)), ((5 5, 6 5, 6 6, 5 5), EMPTY))", "vacío"),
        # Curvas: shapely no las admite y lanzaba NotImplementedError (un 500 en la API).
        ("CURVEPOLYGON (CIRCULARSTRING (0 0, 1 1, 2 0, 1 -1, 0 0))", "lados rectos"),
        ("MULTISURFACE (((0 0, 1 0, 1 1, 0 0)))", "lados rectos"),
        ("CIRCULARSTRING (0 0, 1 1, 2 0)", "lados rectos"),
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


# Todos los motivos de GEOS (TopologyValidationError::errMsg).
MOTIVOS_GEOS = [
    "Topology Validation Error",
    "Repeated Point",
    "Hole lies outside shell",
    "Holes are nested",
    "Interior is disconnected",
    "Self-intersection",
    "Ring Self-intersection",
    "Nested shells",
    "Duplicate Rings",
    "Too few points in geometry component",
    "Invalid Coordinate",
    "Ring is not closed",
]


@pytest.mark.parametrize("motivo", MOTIVOS_GEOS)
def test_todos_los_motivos_de_geos_salen_en_castellano(motivo):
    texto = explicar_motivo_geos(f"{motivo}[577700 4455700]")
    assert motivo not in texto
    assert texto.count("no es válida") == 1
    assert "en un punto en el punto" not in texto
    assert texto.count("en el punto (577700, 4455700)") == 1


def test_contorno_de_tres_vertices_se_explica_en_castellano():
    # GEOS lee este anillo (A, B, A) y luego lo da por no válido con un motivo en inglés.
    motivo = motivo_no_valida(
        leer_wkt("POLYGON ((577700 4455700, 577800 4455700, 577700 4455700))")
    )
    assert motivo is not None
    assert "menos de 3 vértices distintos" in motivo
    assert "Too few" not in motivo


def test_hueco_fuera_del_contorno():
    geometria = leer_wkt("POLYGON ((0 0, 10 0, 10 10, 0 10, 0 0), (20 20, 21 20, 21 21, 20 20))")
    assert "un hueco queda fuera" in motivo_no_valida(geometria)
