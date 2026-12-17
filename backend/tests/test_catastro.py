import time

import httpx
import pytest
import shapely

from fincas.catastro import (
    ClienteCatastro,
    ParcelaCatastro,
    RespuestaCatastro,
    calcular_teselas,
    combinar,
    formatear_bbox,
    interpretar_respuesta,
)

from .utiles import fixture

CABECERA = b'<?xml version="1.0" encoding="ISO-8859-1"?>\n'
NAMESPACES = (
    b'xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:cp="http://inspire.ec.europa.eu/schemas/cp/4.0" '
    b'xmlns="http://www.opengis.net/wfs/2.0"'
)


def coleccion(
    *parcelas: bytes, devueltas: int | None = None, existentes: int | None = None
) -> bytes:
    devueltas = len(parcelas) if devueltas is None else devueltas
    existentes = devueltas if existentes is None else existentes
    return (
        CABECERA
        + b"<FeatureCollection "
        + NAMESPACES
        + f' numberMatched="{existentes}" numberReturned="{devueltas}">'.encode()
        + b"".join(b"<member>" + p + b"</member>" for p in parcelas)
        + b"</FeatureCollection>"
    )


def parcela(
    refcat: str, area: str, *parches: str, srs: str = "http://www.opengis.net/def/crs/EPSG/0/4258"
) -> bytes:
    contenido = "".join(f"<gml:PolygonPatch>{p}</gml:PolygonPatch>" for p in parches)
    return (
        f'<cp:CadastralParcel gml:id="ES.SDGC.CP.{refcat}"><cp:areaValue uom="m2">{area}</cp:areaValue>'
        f'<cp:geometry><gml:MultiSurface srsName="{srs}"><gml:surfaceMember><gml:Surface>'
        f"<gml:patches>{contenido}</gml:patches></gml:Surface></gml:surfaceMember></gml:MultiSurface>"
        f"</cp:geometry><cp:nationalCadastralReference>{refcat}</cp:nationalCadastralReference>"
        f"</cp:CadastralParcel>"
    ).encode()


def anillo(tipo: str, coordenadas_lat_lon: str) -> str:
    return f'<gml:{tipo}><gml:LinearRing><gml:posList srsDimension="2">{coordenadas_lat_lon}</gml:posList></gml:LinearRing></gml:{tipo}>'


# --- Interpretación de respuestas reales ---------------------------------------------------


def test_feature_collection_real_de_los_pinarejos():
    respuesta = interpretar_respuesta(200, fixture("pinarejos_bbox.xml"))
    assert respuesta.estado == "ok"
    assert len(respuesta.parcelas) == 19  # tocan el rectángulo; solo 14 tocan la finca
    assert all(p.refcat.startswith("16255A") for p in respuesta.parcelas)


def test_parcela_de_lugo_vertices_en_orden_longitud_latitud():
    respuesta = interpretar_respuesta(200, fixture("refcat_27023A14100219.xml"))
    assert respuesta.estado == "ok"
    (lugo,) = respuesta.parcelas
    assert lugo.refcat == "27023A14100219"
    assert lugo.superficie_catastro_m2 == 18409.0
    lon, lat = shapely.get_coordinates(lugo.geometria)[0]
    # El GML trae «42.930699 -7.620378» (latitud primero): se ha dado la vuelta.
    assert (lon, lat) == (-7.620378, 42.930699)
    assert lugo.geometria.is_valid and not lugo.geometria_reparada


def test_no_records_founded_es_vacio():
    respuesta = interpretar_respuesta(200, fixture("excepcion_sin_parcelas.xml"))
    assert respuesta.estado == "vacio"
    assert respuesta.parcelas == ()


def test_otro_exception_report_es_fallida_con_su_texto():
    respuesta = interpretar_respuesta(200, fixture("excepcion_refcat_inexistente.xml"))
    assert respuesta.estado == "fallida"
    assert "No se ha encontrado la parcela 16255A99999999" in respuesta.motivo


@pytest.mark.parametrize("codigo", [400, 404, 500, 502, 503])
def test_codigo_http_distinto_de_200_es_fallida(codigo):
    respuesta = interpretar_respuesta(codigo, fixture("pinarejos_bbox.xml"))
    assert respuesta.estado == "fallida"
    assert str(codigo) in respuesta.motivo


@pytest.mark.parametrize(
    "cuerpo",
    [
        b"",
        b"<html><body>Servicio no disponible</body>",
        b'{"error": true}',
        b"\x00\x01\x02",
        b"<a><b></a>",
    ],
)
def test_algo_que_no_es_xml_es_fallida(cuerpo):
    respuesta = interpretar_respuesta(200, cuerpo)
    assert respuesta.estado == "fallida"


def test_xml_valido_pero_inesperado_es_fallida():
    respuesta = interpretar_respuesta(200, b"<html><body>Hola</body></html>")
    assert respuesta.estado == "fallida"
    assert "inesperada" in respuesta.motivo


def test_respuesta_truncada_es_fallida():
    cuerpo = coleccion(
        parcela("16255A50900041", "100", anillo("exterior", "40 -2 40 -1.9 40.1 -1.9 40 -2")),
        devueltas=1,
        existentes=5,
    )
    respuesta = interpretar_respuesta(200, cuerpo)
    assert respuesta.estado == "fallida"
    assert "incompleto" in respuesta.motivo


def test_feature_collection_vacia_es_vacio():
    assert interpretar_respuesta(200, coleccion()).estado == "vacio"


def test_huecos_y_varios_parches():
    exterior = anillo("exterior", "40.0 -2.0 40.0 -1.99 40.01 -1.99 40.01 -2.0 40.0 -2.0")
    hueco = anillo(
        "interior", "40.002 -1.998 40.008 -1.998 40.008 -1.992 40.002 -1.992 40.002 -1.998"
    )
    otro = anillo("exterior", "40.02 -2.0 40.02 -1.99 40.03 -1.99 40.02 -2.0")
    cuerpo = coleccion(parcela("16255A00100001", "123", exterior + hueco, otro))
    (p,) = interpretar_respuesta(200, cuerpo).parcelas
    assert p.geometria.geom_type == "MultiPolygon"
    con_hueco = max(shapely.get_parts(p.geometria), key=lambda g: g.area)
    assert len(con_hueco.interiors) == 1
    assert con_hueco.area == pytest.approx(0.01 * 0.01 - 0.006 * 0.006)


def test_parcela_invalida_del_catastro_se_repara_y_se_avisa():
    lazo = anillo("exterior", "40.0 -2.0 40.01 -1.99 40.0 -1.99 40.01 -2.0 40.0 -2.0")
    (p,) = interpretar_respuesta(200, coleccion(parcela("16255A00100002", "1", lazo))).parcelas
    assert p.geometria.is_valid
    assert p.geometria_reparada is True


def test_sistema_de_coordenadas_inesperado_es_fallida():
    cuerpo = coleccion(
        parcela("16255A00100003", "1", anillo("exterior", "0 0 0 1 1 1 0 0"), srs="EPSG:25830")
    )
    respuesta = interpretar_respuesta(200, cuerpo)
    assert respuesta.estado == "fallida"
    assert "sistema de coordenadas inesperado" in respuesta.detalle


def test_lista_de_coordenadas_impar_es_fallida():
    cuerpo = coleccion(parcela("16255A00100004", "1", anillo("exterior", "40 -2 40 -1.9 40.1")))
    assert interpretar_respuesta(200, cuerpo).estado == "fallida"


def test_acentos_en_iso_8859_1():
    texto = "No se ha encontrado la parcela: categoría rústica".encode("iso-8859-1")
    cuerpo = (
        b'<?xml version=\'1.0\' encoding="ISO-8859-1"?><ExceptionReport xmlns="http://www.opengis.net/ows/1.1">'
        b"<Exception><ExceptionText>" + texto + b"</ExceptionText></Exception></ExceptionReport>"
    )
    respuesta = interpretar_respuesta(200, cuerpo)
    assert respuesta.estado == "fallida"
    assert "categoría rústica" in respuesta.motivo


def test_acentos_en_utf8_aunque_el_xml_declare_iso_8859_1():
    # Lo que hace el Catastro real: declara ISO-8859-1 y manda UTF-8 (sus propios comentarios
    # traen «precisión» como c3 b3). Leído según la declaración saldría «categorÃ­a».
    assert b"precisi\xc3\xb3n" in fixture("pinarejos_bbox.xml")
    texto = "No se ha encontrado la parcela: categoría rústica".encode()
    cuerpo = (
        b'<?xml version=\'1.0\' encoding="ISO-8859-1"?><ExceptionReport xmlns="http://www.opengis.net/ows/1.1">'
        b"<Exception><ExceptionText>" + texto + b"</ExceptionText></Exception></ExceptionReport>"
    )
    respuesta = interpretar_respuesta(200, cuerpo)
    assert "categoría rústica" in respuesta.motivo


@pytest.mark.parametrize(
    "texto",
    ["ORA-12541: TNS:no listener", "java.lang.NullPointerException", "Unhandled exception"],
)
def test_error_tecnico_del_catastro_no_se_muestra_tal_cual(texto):
    cuerpo = (
        b'<?xml version="1.0"?><ExceptionReport xmlns="http://www.opengis.net/ows/1.1">'
        b"<Exception><ExceptionText>" + texto.encode() + b"</ExceptionText></Exception>"
        b"</ExceptionReport>"
    )
    respuesta = interpretar_respuesta(200, cuerpo)
    assert respuesta.estado == "fallida"
    assert texto not in respuesta.motivo and "error interno" in respuesta.motivo
    assert texto in respuesta.detalle  # para quien mantiene la aplicación


@pytest.mark.parametrize(
    "coordenadas",
    [
        "40 -2 40 -1.9 NaN -1.9 40 -2",
        "40 -2 40 -1.9 40.1 inf 40 -2",
        "40 -2 40 -1.9 1e300 -1.9 40 -2",
        "40 -2 40 -1.9 95 -1.9 40 -2",  # latitud imposible
    ],
)
def test_coordenadas_imposibles_del_catastro_son_fallida(coordenadas):
    cuerpo = coleccion(parcela("16255A00100005", "1", anillo("exterior", coordenadas)))
    respuesta = interpretar_respuesta(200, cuerpo)
    assert respuesta.estado == "fallida"
    assert "fuera de rango" in respuesta.detalle


def test_parcela_repetida_en_la_misma_respuesta_cuenta_una_vez():
    cuadrado = anillo("exterior", "40.0 -2.0 40.0 -1.99 40.01 -1.99 40.01 -2.0 40.0 -2.0")
    al_lado = anillo("exterior", "40.0 -1.99 40.0 -1.98 40.01 -1.98 40.01 -1.99 40.0 -1.99")
    igual = interpretar_respuesta(
        200,
        coleccion(
            parcela("16255A00100006", "1", cuadrado), parcela("16255A00100006", "1", cuadrado)
        ),
    )
    assert [p.refcat for p in igual.parcelas] == ["16255A00100006"]
    # Si llegasen dos trozos distintos con la misma referencia, se suman, no se pierde uno.
    (unida,) = interpretar_respuesta(
        200,
        coleccion(
            parcela("16255A00100006", "1", cuadrado), parcela("16255A00100006", "1", al_lado)
        ),
    ).parcelas
    assert unida.geometria.area == pytest.approx(2 * 0.01 * 0.01)


# --- Peticiones ---------------------------------------------------------------------------


def test_bbox_con_latitud_primero_y_punto_decimal():
    # Con la configuración regional española saldría «40,24...» y el Catastro diría «vacío».
    assert formatear_bbox((40.2477209, -2.0867928, 40.2513662, -2.081478)) == (
        "40.2477209,-2.0867928,40.2513662,-2.0814780"
    )


def test_bbox_se_redondea_hacia_fuera():
    lat_min, lon_min, _lat_max, _lon_max = map(
        float, formatear_bbox((40.123456789, -2.123456789, 40.2, -2.1)).split(",")
    )
    assert lat_min <= 40.123456789 and lon_min <= -2.123456789


def test_teselas_finca_pequena_una_sola():
    finca = shapely.box(-2.087, 40.247, -2.081, 40.251)
    assert calcular_teselas(finca, 450, 400, 500) == [(40.247, -2.087, 40.251, -2.081)]


def test_teselas_en_l_se_salta_la_esquina_vacia():
    # L de 3 x 3 teselas sin la esquina superior derecha (2 x 2): 9 - 4 = 5 teselas.
    ele = shapely.Polygon([(0, 0), (3, 0), (3, 1), (1, 1), (1, 3), (0, 3), (0, 0)])
    teselas = calcular_teselas(ele, 3000, 3000, 1000)
    assert len(teselas) == 5
    cubiertas = shapely.union_all([shapely.box(t[1], t[0], t[3], t[2]) for t in teselas])
    assert cubiertas.contains(ele)
    assert teselas == sorted(teselas, key=lambda t: (t[1], t[0]))  # de oeste a este


def test_teselas_una_finca_que_mide_justo_un_multiplo_del_lado():
    # 1.500,004 m con teselas de 500 m son 3 columnas, no 4 (pasaba al redondear las medidas).
    assert len(calcular_teselas(shapely.box(0, 0, 3, 1), 1500.004, 500, 500)) == 3


def test_teselas_una_finca_enorme_se_rechaza_al_momento():
    peninsula = shapely.box(-9.3, 36.0, 3.3, 43.7)  # unos 1.100 x 850 km: millones de celdas
    inicio = time.monotonic()
    assert calcular_teselas(peninsula, 1_136_000, 855_000, 500, maximo=400) is None
    assert time.monotonic() - inicio < 2


def test_teselas_dos_trozos_muy_lejos_son_pocas_teselas():
    # Una finca en dos trozos, uno en Galicia y otro en Cataluña: la envolvente es enorme,
    # pero solo hace falta preguntar por las teselas de cada trozo.
    trozos = shapely.MultiPolygon(
        [shapely.box(-8.5, 42.0, -8.499, 42.001), shapely.box(2.0, 41.5, 2.001, 41.501)]
    )
    inicio = time.monotonic()
    teselas = calcular_teselas(trozos, 870_000, 55_000, 500, maximo=400)
    assert teselas is not None and 2 <= len(teselas) <= 8
    assert time.monotonic() - inicio < 2


def test_combinar_deduplica_y_una_fallida_manda():
    a = ParcelaCatastro("A", 1.0, shapely.box(0, 0, 1, 1))
    b = ParcelaCatastro("B", 1.0, shapely.box(1, 0, 2, 1))
    ok = combinar(
        [RespuestaCatastro("ok", (a, b)), RespuestaCatastro("ok", (b,)), RespuestaCatastro("vacio")]
    )
    assert (
        ok.estado == "ok" and [p.refcat for p in ok.parcelas] == ["A", "B"] and ok.peticiones == 3
    )
    mal = combinar([RespuestaCatastro("ok", (a,)), RespuestaCatastro("fallida", motivo="caído")])
    assert mal.estado == "fallida" and mal.parcelas == () and "1 de las 2" in mal.motivo
    assert combinar([RespuestaCatastro("vacio"), RespuestaCatastro("vacio")]).estado == "vacio"


def test_cliente_pide_lo_que_espera_el_catastro(catastro_falso):
    with ClienteCatastro(catastro_falso.url) as cliente:
        respuesta = cliente.consultar_bbox((40.2477209, -2.0867928, 40.2513662, -2.081478))
    assert respuesta.estado == "ok"
    (peticion,) = catastro_falso.peticiones
    assert peticion["typenames"] == "cp:CadastralParcel"
    assert peticion["srsname"] == "EPSG::4258"
    assert peticion["bbox"] == "40.2477209,-2.0867928,40.2513662,-2.0814780"


def test_cliente_tiempo_agotado(catastro_falso):
    catastro_falso.responder(fixture("pinarejos_bbox.xml"), retraso_s=2)
    inicio = time.monotonic()
    with ClienteCatastro(catastro_falso.url, timeout_s=0.3) as cliente:
        respuesta = cliente.consultar_bbox((40, -2, 40.1, -1.9))
    assert time.monotonic() - inicio < 1.5
    assert respuesta.estado == "fallida"
    assert "tardado demasiado" in respuesta.motivo


def test_cliente_conexion_rechazada(puerto_cerrado):
    with ClienteCatastro(f"http://127.0.0.1:{puerto_cerrado}/wfs", timeout_s=2) as cliente:
        respuesta = cliente.consultar_bbox((40, -2, 40.1, -1.9))
    assert respuesta.estado == "fallida"
    assert "No se ha podido conectar" in respuesta.motivo


def test_cliente_url_no_valida():
    with ClienteCatastro("esto-no-es-una-url", timeout_s=1) as cliente:
        respuesta = cliente.consultar_bbox((40, -2, 40.1, -1.9))
    assert respuesta.estado == "fallida"


def test_cliente_por_teselas_hace_varias_peticiones(catastro_falso):
    finca = shapely.box(-2.10, 40.24, -2.08, 40.26)  # unos 1,7 x 2,2 km
    with ClienteCatastro(catastro_falso.url, tesela_m=1000) as cliente:
        respuesta = cliente.parcelas_en(finca, 1700, 2200)
    assert len(catastro_falso.peticiones) == 6
    assert respuesta.estado == "ok"
    assert respuesta.peticiones == 6
    assert len(respuesta.parcelas) == 19  # las mismas 19 en cada tesela, sin repetir


def test_cliente_limite_de_teselas(catastro_falso):
    finca = shapely.box(-2.5, 40.0, -2.0, 40.5)
    with ClienteCatastro(catastro_falso.url, tesela_m=500, max_teselas=10) as cliente:
        respuesta = cliente.parcelas_en(finca, 42_000, 55_000)
    assert respuesta.estado == "fallida"
    assert "demasiado grande" in respuesta.motivo
    assert catastro_falso.peticiones == []


def test_cliente_no_espera_al_resto_de_teselas_si_falla_una(catastro_falso):
    # 16 teselas de 2 en 2 con el Catastro colgado: sin cortar al primer fallo serían 8 tandas
    # de espera (unos 2,4 s); cortando, una sola.
    catastro_falso.responder(fixture("pinarejos_bbox.xml"), retraso_s=3)
    finca = shapely.box(-2.10, 40.24, -2.08, 40.26)
    inicio = time.monotonic()
    with ClienteCatastro(
        catastro_falso.url, timeout_s=0.3, tesela_m=500, concurrencia=2
    ) as cliente:
        respuesta = cliente.parcelas_en(finca, 2000, 2000)
    assert time.monotonic() - inicio < 1.5
    assert respuesta.estado == "fallida"
    assert "tardado demasiado" in respuesta.motivo
    assert "una de las 16 consultas" in respuesta.motivo
    assert respuesta.peticiones < 16


@pytest.mark.parametrize(
    ("error", "texto"),
    [
        (httpx.RemoteProtocolError("Server disconnected"), "se cortó"),
        (httpx.ReadError("connection reset"), "se cortó"),
        (httpx.DecodingError("bad gzip"), "no se puede leer"),
    ],
)
def test_cliente_conexion_cortada_o_respuesta_danada(error, texto):
    def cortar(_peticion):
        raise error

    with ClienteCatastro("http://catastro.test/wfs", transporte=httpx.MockTransport(cortar)) as c:
        respuesta = c.consultar_bbox((40, -2, 40.1, -1.9))
    assert respuesta.estado == "fallida"
    assert texto in respuesta.motivo
