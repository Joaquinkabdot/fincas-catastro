"""Contrato de la API y su reacción a los fallos del Catastro (con un Catastro falso)."""

import importlib
import json
import threading
import time
from datetime import datetime, timedelta

import pytest
import shapely.affinity
import shapely.wkt
from fastapi.testclient import TestClient
from pyproj import CRS

from fincas.api import servicio

from .utiles import DUDOSA_WKT, PINAREJOS_WKT, REFCATS_PINAREJOS, fixture

PINAREJOS = {"nombre": "Los Pinarejos", "geometria": PINAREJOS_WKT, "crs": "EPSG:23030"}


def comprobar_finca(finca: dict) -> None:
    """Campos que exige el contrato, con sus tipos."""
    assert isinstance(finca["id"], int)
    assert isinstance(finca["nombre"], str)
    assert isinstance(finca["superficie_ha"], float)
    for parcela in finca["parcelas"]:
        assert {"refcat", "ha_dentro", "pct_finca", "pct_parcela"} <= parcela.keys()
    (capa,) = finca["capas"]
    assert capa["capa"] == "catastro"
    assert capa["estado"] in ("ok", "vacio", "fallida")
    assert "motivo" in capa


def comprobar_error(respuesta, codigo: int = 422) -> str:
    assert respuesta.status_code == codigo, respuesta.text
    cuerpo = respuesta.json()
    assert list(cuerpo) == ["detail"]
    assert isinstance(cuerpo["detail"], str) and cuerpo["detail"]
    return cuerpo["detail"]


def test_alta_de_los_pinarejos(api):
    respuesta = api.post("/fincas", json=PINAREJOS)
    assert respuesta.status_code == 201
    finca = respuesta.json()
    comprobar_finca(finca)
    assert respuesta.headers["Location"] == f"/fincas/{finca['id']}"
    assert finca["superficie_ha"] == pytest.approx(13.6001, abs=0.0001)
    assert finca["capas"][0]["estado"] == "ok"
    assert finca["capas"][0]["motivo"] is None
    assert {p["refcat"] for p in finca["parcelas"]} == REFCATS_PINAREJOS
    assert sum(p["pct_finca"] for p in finca["parcelas"]) == pytest.approx(100, abs=0.001)
    assert finca["suma_pct_finca"] == pytest.approx(100, abs=1e-4)
    assert finca["crs"] == "EPSG:23030" and finca["crs_calculo"] == "EPSG:25830"
    assert "ED50 to ETRS89 (12)" in finca["transformacion"]["descripcion"]
    assert finca["geometria"]["type"] == "Polygon"
    assert all(p["geometria"]["type"] in ("Polygon", "MultiPolygon") for p in finca["parcelas"])


def test_listado_y_detalle(api):
    creada = api.post("/fincas", json=PINAREJOS).json()
    otra = api.post("/fincas", json={**PINAREJOS, "nombre": "Otra"}).json()

    listado = api.get("/fincas")
    assert listado.status_code == 200
    filas = listado.json()
    assert [f["id"] for f in filas] == [creada["id"], otra["id"]]
    for fila in filas:
        assert {"id", "nombre", "superficie_ha"} <= fila.keys()
    assert (
        filas[0]["nombre"] == "Los Pinarejos"
        and filas[0]["superficie_ha"] == creada["superficie_ha"]
    )

    detalle = api.get(f"/fincas/{creada['id']}")
    assert detalle.status_code == 200
    comprobar_finca(detalle.json())
    assert detalle.json()["parcelas"] == creada["parcelas"]


def test_listado_vacio(api):
    assert api.get("/fincas").json() == []


def test_las_fechas_llevan_zona_horaria(api):
    """SQLite no guarda la zona: sin ella, el navegador tomaría la hora UTC por hora local."""
    creada = api.post("/fincas", json=PINAREJOS).json()
    leida = api.get(f"/fincas/{creada['id']}").json()
    (fila,) = api.get("/fincas").json()
    fechas = [leida["creada_en"], leida["actualizada_en"], leida["capas"][0]["consultada_en"]]
    for fecha in [*fechas, fila["creada_en"]]:
        assert datetime.fromisoformat(fecha).utcoffset() == timedelta(0), fecha
    assert leida["creada_en"] == creada["creada_en"] == fila["creada_en"]


@pytest.mark.parametrize(
    "finca_id",
    # «²» cumple isdigit() pero int() no lo entiende; 2147483648 no cabe en un INTEGER de
    # PostgreSQL (con SQLite no se nota: lo comprueba la CI contra PostgreSQL).
    ["999999", "0", "abc", "1.5", "-1", "²", "2147483648", "99999999999999999999"],
)
def test_finca_que_no_existe_es_404(api, finca_id):
    comprobar_error(api.get(f"/fincas/{finca_id}"), 404)


# --- Entradas no válidas: 4xx con {"detail": "mensaje"} -----------------------------------


def test_sin_crs_se_rechaza(api):
    detalle = comprobar_error(api.post("/fincas", json={**PINAREJOS, "crs": None}))
    assert "sistema de coordenadas" in detalle


def test_sin_campo_crs_se_rechaza(api):
    detalle = comprobar_error(api.post("/fincas", json={"nombre": "X", "geometria": PINAREJOS_WKT}))
    assert "sistema de coordenadas" in detalle


def test_finca_dudosa_se_rechaza_con_los_dos_motivos(api):
    detalle = comprobar_error(
        api.post("/fincas", json={"nombre": "Dudosa", "geometria": DUDOSA_WKT, "crs": None})
    )
    assert "sistema de coordenadas" in detalle and "se cruza consigo mismo" in detalle
    assert api.get("/fincas").json() == []  # no se guarda nada


@pytest.mark.parametrize(
    ("cuerpo", "texto"),
    [
        ({"nombre": "X", "crs": "EPSG:23030"}, "Falta el campo «geometria»"),
        ({"geometria": PINAREJOS_WKT, "crs": "EPSG:23030"}, "Falta el campo «nombre»"),
        ({"nombre": "   ", "geometria": PINAREJOS_WKT, "crs": "EPSG:23030"}, "nombre"),
        ({"nombre": "X", "geometria": 42, "crs": "EPSG:23030"}, "tiene que ser texto"),
        (
            {"nombre": "X", "geometria": "no es WKT", "crs": "EPSG:23030"},
            "No entendemos la geometría",
        ),
        ({"nombre": "X", "geometria": "POINT (1 2)", "crs": "EPSG:23030"}, "polígono"),
        ({"nombre": "X", "geometria": PINAREJOS_WKT, "crs": "EPSG:12345678"}, "No reconocemos"),
        ({"nombre": "X", "geometria": PINAREJOS_WKT, "crs": "EPSG:4258"}, "no parecen grados"),
        ({"nombre": "X" * 201, "geometria": PINAREJOS_WKT, "crs": "EPSG:23030"}, "demasiado largo"),
        ([1, 2, 3], "objeto JSON"),
    ],
)
def test_entradas_no_validas(api, cuerpo, texto):
    assert texto in comprobar_error(api.post("/fincas", json=cuerpo))


def test_cuerpo_que_no_es_json(api):
    respuesta = api.post(
        "/fincas", content=b"{esto no es json", headers={"Content-Type": "application/json"}
    )
    assert "JSON" in comprobar_error(respuesta)


def test_cuerpo_json_sin_la_cabecera_de_json(api):
    # Lo que manda «curl -d '{...}'» si no se le añade -H "Content-Type: application/json".
    respuesta = api.post(
        "/fincas",
        content=json.dumps(PINAREJOS).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    detalle = comprobar_error(respuesta)
    assert "Content-Type: application/json" in detalle
    assert "application/x-www-form-urlencoded" in detalle


def test_cuerpo_en_otra_codificacion_se_explica_en_castellano(api):
    cuerpo = json.dumps({**PINAREJOS, "nombre": "Peñascal"}, ensure_ascii=False)
    respuesta = api.post(
        "/fincas", content=cuerpo.encode("latin-1"), headers={"Content-Type": "application/json"}
    )
    assert "UTF-8" in comprobar_error(respuesta, 400)


@pytest.mark.parametrize(
    "cambio",
    [
        {"nombre": "Los\x00Pinarejos"},
        {"geometria": PINAREJOS_WKT + "\x00"},
        {"crs": "EPSG:23030\x00"},  # PROJ leería «EPSG:23030» y se aceptaría
    ],
)
def test_caracter_nul_se_rechaza(api, cambio):
    detalle = comprobar_error(api.post("/fincas", json={**PINAREJOS, **cambio}))
    (campo,) = cambio
    assert f"«{campo}»" in detalle and "NUL" in detalle
    assert api.get("/fincas").json() == []


def test_error_inesperado_responde_json_con_detail(api, monkeypatch):
    def romper(_sesion):
        raise RuntimeError("fallo simulado")

    # Por módulo: «fincas.api.app» como texto sería la aplicación que exporta fincas.api.
    monkeypatch.setattr(importlib.import_module("fincas.api.app"), "listar", romper)
    sin_excepciones = TestClient(api.app, raise_server_exceptions=False)
    assert "error interno" in comprobar_error(sin_excepciones.get("/fincas"), 500)


def test_error_inesperado_con_el_catastro_guarda_la_finca(api, monkeypatch):
    def romper(_finca, _cliente):
        raise ValueError("respuesta imprevista")

    monkeypatch.setattr("fincas.api.servicio.consultar_catastro", romper)
    respuesta = api.post("/fincas", json=PINAREJOS)
    assert respuesta.status_code == 201
    capa = respuesta.json()["capas"][0]
    assert capa["estado"] == "fallida"
    assert "error interno" in capa["motivo"]
    assert api.get(f"/fincas/{respuesta.json()['id']}").json()["superficie_ha"] == pytest.approx(
        13.6001, abs=0.0001
    )


def test_crs_como_numero_tambien_vale(api):
    respuesta = api.post("/fincas", json={**PINAREJOS, "crs": 23030})
    assert respuesta.status_code == 201
    assert respuesta.json()["crs"] == "EPSG:23030"


@pytest.mark.parametrize("crs", [{"type": "name"}, 1.5, ["EPSG:23030"]])
def test_crs_de_otro_tipo_se_explica_sin_detalles_internos(api, crs):
    detalle = comprobar_error(api.post("/fincas", json={**PINAREJOS, "crs": crs}))
    assert detalle == (
        "El campo «crs» tiene que ser un texto como «EPSG:25830» o el número del código EPSG."
    )


NOMBRE_CRS_SIN_CODIGO = "ED50 / UTM 30 con falso este de 400 km"


def _crs_sin_codigo_epsg() -> str:
    """ED50 / UTM 30 con el falso este en 400 km: un CRS válido que no tiene código EPSG."""
    datos = CRS("EPSG:23030").to_json_dict()
    datos.pop("id")
    datos["name"] = NOMBRE_CRS_SIN_CODIGO
    datos["conversion"].pop("id", None)  # según la versión de PROJ, la conversión lo lleva
    datos["conversion"]["name"] = "UTM 30 con falso este de 400 km"
    for parametro in datos["conversion"]["parameters"]:
        if parametro["name"] == "False easting":
            parametro["value"] = 400_000
    return CRS.from_json_dict(datos).to_wkt()


@pytest.mark.parametrize("asincrono", ["false", "true"])
def test_crs_sin_codigo_epsg_se_puede_volver_a_analizar(api, asincrono):
    """Se guarda el CRS tal como llegó: con solo su nombre no se podría repetir el análisis
    (y en el modo asíncrono, el que usa la web, ni siquiera el primero)."""
    crs = _crs_sin_codigo_epsg()
    assert CRS(crs).to_authority() is None
    desplazada = shapely.affinity.translate(shapely.wkt.loads(PINAREJOS_WKT), xoff=-100_000)
    cuerpo = {"nombre": "Sin código EPSG", "geometria": desplazada.wkt, "crs": crs}

    respuesta = api.post(f"/fincas?asincrono={asincrono}", json=cuerpo)
    assert respuesta.status_code == 201
    finca = esperar_analisis(api, respuesta.json()["id"])
    assert finca["crs"] == NOMBRE_CRS_SIN_CODIGO
    assert finca["superficie_ha"] == pytest.approx(13.6001, abs=0.0001)
    assert finca["capas"][0]["estado"] == "ok", finca["capas"][0]["motivo"]
    assert {p["refcat"] for p in finca["parcelas"]} == REFCATS_PINAREJOS

    repetido = api.post(f"/fincas/{finca['id']}/analisis")
    assert repetido.status_code == 200
    assert repetido.json()["capas"][0]["estado"] == "ok"
    assert repetido.json()["parcelas"] == finca["parcelas"]


# --- Fallos del Catastro: la finca se guarda con la capa «fallida» y el motivo ------------


@pytest.mark.parametrize(
    ("cuerpo", "estado_http", "retraso_s", "estado", "texto"),
    [
        (fixture("excepcion_sin_parcelas.xml"), 200, 0, "vacio", "no tiene parcelas"),
        (fixture("excepcion_refcat_inexistente.xml"), 200, 0, "fallida", "ha devuelto un error"),
        (b"<html>Error</html", 200, 0, "fallida", "no se puede leer"),
        (fixture("pinarejos_bbox.xml"), 500, 0, "fallida", "código 500"),
        (fixture("pinarejos_bbox.xml"), 200, 2, "fallida", "tardado demasiado"),
    ],
)
def test_fallos_del_catastro(api, cuerpo, estado_http, retraso_s, estado, texto):
    api.catastro.responder(cuerpo, estado_http=estado_http, retraso_s=retraso_s)
    respuesta = api.post("/fincas", json=PINAREJOS)
    assert respuesta.status_code == 201
    finca = respuesta.json()
    comprobar_finca(finca)
    capa = finca["capas"][0]
    assert capa["estado"] == estado
    assert texto in capa["motivo"]
    assert finca["parcelas"] == []
    assert finca["superficie_ha"] == pytest.approx(
        13.6001, abs=0.0001
    )  # la superficie no depende del Catastro
    assert api.get(f"/fincas/{finca['id']}").json()["capas"][0]["estado"] == estado


def test_catastro_inalcanzable(api, monkeypatch, puerto_cerrado):
    monkeypatch.setenv("CATASTRO_WFS_URL", f"http://127.0.0.1:{puerto_cerrado}/wfs")
    finca = api.post("/fincas", json=PINAREJOS).json()
    assert finca["capas"][0]["estado"] == "fallida"
    assert "No se ha podido conectar" in finca["capas"][0]["motivo"]


def test_reintentar_el_analisis_cuando_el_catastro_vuelve(api):
    api.catastro.responder(b"caido", estado_http=503)
    finca = api.post("/fincas", json=PINAREJOS).json()
    assert finca["capas"][0]["estado"] == "fallida"

    api.catastro.responder(fixture("pinarejos_bbox.xml"))
    respuesta = api.post(f"/fincas/{finca['id']}/analisis")
    assert respuesta.status_code == 200
    assert respuesta.json()["capas"][0]["estado"] == "ok"
    assert len(api.get(f"/fincas/{finca['id']}").json()["parcelas"]) == 14


def esperar_analisis(api, finca_id: int) -> dict:
    """La finca cuando el Catastro deja de estar «pendiente» (o tras 5 s)."""
    for _ in range(50):
        detalle = api.get(f"/fincas/{finca_id}").json()
        if detalle["capas"][0]["estado"] != "pendiente":
            break
        time.sleep(0.1)
    return detalle


def test_modo_asincrono(api):
    api.catastro.responder(fixture("pinarejos_bbox.xml"), retraso_s=0.3)
    respuesta = api.post("/fincas?asincrono=true", json=PINAREJOS)
    assert respuesta.status_code == 201
    finca = respuesta.json()
    assert finca["capas"][0]["estado"] in ("pendiente", "ok")
    detalle = esperar_analisis(api, finca["id"])
    assert detalle["capas"][0]["estado"] == "ok"
    assert len(detalle["parcelas"]) == 14


def test_modo_asincrono_no_espera_al_catastro_ni_ocupa_los_hilos_de_las_peticiones(
    api, monkeypatch
):
    hilos = []
    original = servicio.analizar

    def analizar_anotando(sesion, registro):
        hilos.append(threading.current_thread().name)
        return original(sesion, registro)

    monkeypatch.setattr(servicio, "analizar", analizar_anotando)
    monkeypatch.setenv("CATASTRO_TIMEOUT_S", "5")  # margen para una CI lenta
    api.catastro.responder(fixture("pinarejos_bbox.xml"), retraso_s=2)
    inicio = time.monotonic()
    respuesta = api.post("/fincas?asincrono=true", json=PINAREJOS)
    assert time.monotonic() - inicio < 1.5  # no espera a los 2 s del Catastro
    assert respuesta.json()["capas"][0]["estado"] == "pendiente"
    assert esperar_analisis(api, respuesta.json()["id"])["capas"][0]["estado"] == "ok"
    assert hilos and all(nombre.startswith("analisis") for nombre in hilos)


def test_documentacion_openapi(api):
    esquema = api.get("/openapi.json").json()
    assert {"/fincas", "/fincas/{finca_id}"} <= esquema["paths"].keys()
