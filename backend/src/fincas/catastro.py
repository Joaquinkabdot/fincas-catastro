"""Cliente del WFS INSPIRE de parcelas catastrales.

Cómo se interpreta cada respuesta (el Catastro devuelve casi siempre HTTP 200):

==============================================================  =========
Respuesta                                                       Estado
==============================================================  =========
``FeatureCollection`` con parcelas                              ok
``ExceptionReport`` con «No records founded»                    vacio
Otro ``ExceptionReport``, HTTP distinto de 200, algo que no es  fallida
XML, error de conexión o tiempo de espera agotado
==============================================================  =========

Con ``srsname=EPSG::4258`` el Catastro espera el ``bbox`` en orden latitud, longitud y
devuelve los vértices (``gml:posList``) también en latitud, longitud: aquí se les da la
vuelta para trabajar siempre con (x = longitud, y = latitud).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Literal
from xml.etree.ElementTree import Element, ParseError

import httpx
import numpy as np
import shapely
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from . import __version__
from .config import Ajustes, leer_ajustes

NS_GML = "http://www.opengis.net/gml/3.2"
NS_CP = "http://inspire.ec.europa.eu/schemas/cp/4.0"
TEXTO_SIN_PARCELAS = "no records founded"
MOTIVO_SIN_PARCELAS = "El Catastro no tiene parcelas en esta zona."

Estado = Literal["ok", "vacio", "fallida"]

#: Una tesela: (lat_min, lon_min, lat_max, lon_max), el orden que espera el Catastro.
Tesela = tuple[float, float, float, float]


@dataclass(frozen=True)
class ParcelaCatastro:
    refcat: str
    #: Superficie que declara el Catastro (``cp:areaValue``), en m².
    superficie_catastro_m2: float | None
    #: Polígono en ETRS89 con x = longitud, y = latitud.
    geometria: BaseGeometry
    #: True si la geometría que mandó el Catastro no era válida y hubo que arreglarla
    #: para poder recortarla (nunca se hace con la finca del usuario).
    geometria_reparada: bool = False


@dataclass(frozen=True)
class RespuestaCatastro:
    estado: Estado
    parcelas: tuple[ParcelaCatastro, ...] = ()
    #: Motivo en lenguaje llano (se muestra al usuario).
    motivo: str | None = None
    #: Detalle técnico para quien mantenga la aplicación.
    detalle: str | None = None
    peticiones: int = 1


def _fallida(motivo: str, detalle: str | None = None) -> RespuestaCatastro:
    return RespuestaCatastro("fallida", motivo=motivo, detalle=detalle)


# ---------------------------------------------------------------------------
# Interpretación de la respuesta
# ---------------------------------------------------------------------------


def interpretar_respuesta(codigo_http: int, cuerpo: bytes) -> RespuestaCatastro:
    """Clasifica la respuesta del WFS en ok / vacio / fallida y lee las parcelas."""
    if codigo_http != 200:
        return _fallida(
            f"El servicio del Catastro ha devuelto un error (código {codigo_http}).",
            f"HTTP {codigo_http}: {_resumen(cuerpo)}",
        )
    try:
        # bytes, no texto: el XML declara ISO-8859-1 aunque la cabecera HTTP diga UTF-8.
        raiz = fromstring(cuerpo)
    except (ParseError, DefusedXmlException, ValueError) as error:
        return _fallida(
            "El Catastro ha devuelto una respuesta que no se puede leer (no es XML).",
            f"{type(error).__name__}: {error}. Inicio: {_resumen(cuerpo)}",
        )

    etiqueta = _nombre_local(raiz.tag)
    if etiqueta == "ExceptionReport":
        texto = " ".join(
            (nodo.text or "").strip()
            for nodo in raiz.iter()
            if _nombre_local(nodo.tag) == "ExceptionText" and (nodo.text or "").strip()
        )
        if TEXTO_SIN_PARCELAS in texto.lower():
            return RespuestaCatastro("vacio", motivo=MOTIVO_SIN_PARCELAS, detalle=texto)
        return _fallida(
            f"El Catastro ha devuelto un error: «{texto[:200] or 'sin detalle'}».",
            f"ExceptionReport: {texto or _resumen(cuerpo)}",
        )
    if etiqueta != "FeatureCollection":
        return _fallida(
            "El Catastro ha devuelto una respuesta inesperada.",
            f"Elemento raíz «{etiqueta}». Inicio: {_resumen(cuerpo)}",
        )

    try:
        parcelas = [_leer_parcela(nodo) for nodo in raiz.iter(f"{{{NS_CP}}}CadastralParcel")]
    except ValueError as error:
        return _fallida(
            "El Catastro ha devuelto una parcela que no se puede leer.",
            f"Parcela ilegible: {error}",
        )

    devueltas, existentes = raiz.get("numberReturned", ""), raiz.get("numberMatched", "")
    if devueltas.isdigit() and existentes.isdigit() and int(devueltas) < int(existentes):
        return _fallida(
            f"El Catastro solo ha devuelto {devueltas} de {existentes} parcelas, así que el "
            "resultado estaría incompleto.",
            f"numberReturned={devueltas} numberMatched={existentes}",
        )
    if not parcelas:
        return RespuestaCatastro(
            "vacio", motivo=MOTIVO_SIN_PARCELAS, detalle="FeatureCollection vacía"
        )
    return RespuestaCatastro("ok", tuple(parcelas))


def _leer_parcela(nodo: Element) -> ParcelaCatastro:
    refcat = _texto(nodo, f"{{{NS_CP}}}nationalCadastralReference") or (
        nodo.get(f"{{{NS_GML}}}id") or ""
    ).removeprefix("ES.SDGC.CP.")
    if not refcat:
        raise ValueError("parcela sin referencia catastral")

    area = _texto(nodo, f"{{{NS_CP}}}areaValue")
    try:
        superficie = float(area) if area else None
    except ValueError as error:
        raise ValueError(f"{refcat}: superficie «{area}» no numérica") from error

    geometria_gml = nodo.find(f"{{{NS_CP}}}geometry")
    if geometria_gml is None:
        raise ValueError(f"{refcat}: sin geometría")
    for elemento in geometria_gml.iter():
        srs = elemento.get("srsName")
        if srs and not srs.rstrip("/").endswith("4258"):
            raise ValueError(f"{refcat}: sistema de coordenadas inesperado ({srs})")

    poligonos = []
    for elemento in geometria_gml.iter():
        if _nombre_local(elemento.tag) not in ("PolygonPatch", "Polygon"):
            continue
        exterior = elemento.find(f"{{{NS_GML}}}exterior")
        if exterior is None:
            raise ValueError(f"{refcat}: polígono sin contorno exterior")
        huecos = [_anillo(h, refcat) for h in elemento.findall(f"{{{NS_GML}}}interior")]
        poligonos.append(Polygon(_anillo(exterior, refcat), huecos))
    if not poligonos:
        raise ValueError(f"{refcat}: sin polígonos")

    reparada = False
    validos = []
    for poligono in poligonos:
        if not poligono.is_valid:
            # Dato del Catastro, no del usuario: se arregla para poder recortarlo y se avisa.
            poligono = shapely.make_valid(poligono)
            reparada = True
        validos.append(poligono)
    geometria = validos[0] if len(validos) == 1 else shapely.union_all(validos)
    return ParcelaCatastro(refcat, superficie, geometria, reparada)


def _anillo(contorno: Element, refcat: str) -> list[tuple[float, float]]:
    """Lee un ``gml:exterior``/``gml:interior`` y devuelve los vértices como (lon, lat)."""
    pos_list = contorno.find(f".//{{{NS_GML}}}posList")
    if pos_list is not None:
        dimension = int(pos_list.get("srsDimension") or 2)
        valores = (pos_list.text or "").split()
    else:  # variante con un gml:pos por vértice
        posiciones = contorno.findall(f".//{{{NS_GML}}}pos")
        dimension = len((posiciones[0].text or "").split()) if posiciones else 2
        valores = [v for p in posiciones for v in (p.text or "").split()]
    if dimension < 2 or not valores or len(valores) % dimension:
        raise ValueError(f"{refcat}: lista de coordenadas incompleta")
    try:
        numeros = np.asarray(valores, dtype=float).reshape(-1, dimension)
    except ValueError as error:
        raise ValueError(f"{refcat}: coordenadas no numéricas") from error
    # EPSG:4258 en GML 3.2: primero latitud y después longitud. Se da la vuelta.
    return list(zip(numeros[:, 1].tolist(), numeros[:, 0].tolist(), strict=True))


def _texto(nodo: Element, ruta: str) -> str | None:
    encontrado = nodo.find(ruta)
    if encontrado is None or encontrado.text is None:
        return None
    return encontrado.text.strip() or None


def _nombre_local(etiqueta: str) -> str:
    return etiqueta.rsplit("}", 1)[-1]


def _resumen(cuerpo: bytes, largo: int = 160) -> str:
    texto = cuerpo[:largo].decode("utf-8", errors="replace")
    return " ".join(texto.split()) or "(vacía)"


# ---------------------------------------------------------------------------
# Peticiones
# ---------------------------------------------------------------------------


def formatear_bbox(tesela: Tesela) -> str:
    """``lat_min,lon_min,lat_max,lon_max`` con punto decimal y redondeo hacia fuera (~1 cm).

    Con coma decimal el Catastro no da error: contesta «No records founded».
    """
    lat_min, lon_min, lat_max, lon_max = tesela
    escala = 10_000_000
    valores = (
        math.floor(lat_min * escala) / escala,
        math.floor(lon_min * escala) / escala,
        math.ceil(lat_max * escala) / escala,
        math.ceil(lon_max * escala) / escala,
    )
    return ",".join(f"{v:.7f}" for v in valores)


def calcular_teselas(
    geometria_etrs89: BaseGeometry, ancho_m: float, alto_m: float, lado_m: float
) -> list[Tesela]:
    """Divide la envolvente de la finca en teselas de ``lado_m`` como mucho.

    Solo se devuelven las teselas que comparten superficie con la finca: en una finca con
    forma de L no se pregunta por la esquina vacía, ni por las celdas que solo rozan su
    borde. Toda parcela que se solapa con la finca se solapa con alguna de esas teselas,
    así que no se pierde ninguna.
    """
    oeste, sur, este, norte = geometria_etrs89.bounds
    columnas = max(1, math.ceil(ancho_m / lado_m))
    filas = max(1, math.ceil(alto_m / lado_m))
    xs = np.linspace(oeste, este, columnas + 1)
    ys = np.linspace(sur, norte, filas + 1)
    teselas: list[Tesela] = []
    for i in range(columnas):
        for j in range(filas):
            celda = shapely.box(xs[i], ys[j], xs[i + 1], ys[j + 1])
            if geometria_etrs89.intersects(celda) and not geometria_etrs89.touches(celda):
                teselas.append((float(ys[j]), float(xs[i]), float(ys[j + 1]), float(xs[i + 1])))
    return teselas


def combinar(respuestas: Sequence[RespuestaCatastro]) -> RespuestaCatastro:
    """Une las respuestas de varias teselas. Si falla una, falla la capa entera."""
    total = len(respuestas)
    fallidas = [r for r in respuestas if r.estado == "fallida"]
    if fallidas:
        motivo = fallidas[0].motivo or "El Catastro ha fallado."
        if total > 1:
            motivo += f" Han fallado {len(fallidas)} de las {total} consultas por zonas."
        return RespuestaCatastro(
            "fallida", motivo=motivo, detalle=fallidas[0].detalle, peticiones=total
        )
    unicas: dict[str, ParcelaCatastro] = {}
    for respuesta in respuestas:
        for parcela in respuesta.parcelas:
            unicas.setdefault(parcela.refcat, parcela)  # una parcela grande sale en varias teselas
    if not unicas:
        return RespuestaCatastro("vacio", motivo=MOTIVO_SIN_PARCELAS, peticiones=total)
    return RespuestaCatastro("ok", tuple(unicas.values()), peticiones=total)


class ClienteCatastro:
    """Consultas al WFS de parcelas. Usar con ``with`` para cerrar las conexiones."""

    def __init__(
        self,
        url: str,
        *,
        timeout_s: float = 20.0,
        tesela_m: float = 500.0,
        max_teselas: int = 400,
        concurrencia: int = 4,
        transporte: httpx.BaseTransport | None = None,
    ):
        self.url = url
        self.timeout_s = timeout_s
        self.tesela_m = tesela_m
        self.max_teselas = max_teselas
        self.concurrencia = concurrencia
        self._http = httpx.Client(
            timeout=httpx.Timeout(timeout_s),
            follow_redirects=True,
            headers={"User-Agent": f"fincas-demo/{__version__} (prueba tecnica)"},
            transport=transporte,
        )

    @classmethod
    def desde_ajustes(
        cls, ajustes: Ajustes | None = None, transporte: httpx.BaseTransport | None = None
    ) -> ClienteCatastro:
        ajustes = ajustes or leer_ajustes()
        return cls(
            ajustes.catastro_wfs_url,
            timeout_s=ajustes.catastro_timeout_s,
            tesela_m=ajustes.catastro_tesela_m,
            max_teselas=ajustes.catastro_max_teselas,
            concurrencia=ajustes.catastro_concurrencia,
            transporte=transporte,
        )

    def __enter__(self) -> ClienteCatastro:
        return self

    def __exit__(self, *_exc) -> None:
        self.cerrar()

    def cerrar(self) -> None:
        self._http.close()

    def consultar_bbox(self, tesela: Tesela) -> RespuestaCatastro:
        return self._pedir(
            {
                "service": "wfs",
                "version": "2",
                "request": "getfeature",
                "typenames": "cp:CadastralParcel",
                "srsname": "EPSG::4258",
                "bbox": formatear_bbox(tesela),
            }
        )

    def consultar_refcat(self, refcat: str) -> RespuestaCatastro:
        return self._pedir(
            {
                "service": "wfs",
                "version": "2",
                "request": "getfeature",
                "STOREDQUERIE_ID": "GetParcel",
                "srsname": "EPSG::4258",
                "refcat": refcat,
            }
        )

    def parcelas_en(
        self, geometria_etrs89: BaseGeometry, ancho_m: float, alto_m: float
    ) -> RespuestaCatastro:
        """Todas las parcelas que tocan la finca, por teselas si es grande."""
        teselas = calcular_teselas(geometria_etrs89, ancho_m, alto_m, self.tesela_m)
        if len(teselas) > self.max_teselas:
            return _fallida(
                "La finca es demasiado grande para consultarla al Catastro de una vez "
                f"(harían falta {len(teselas)} consultas y el máximo es {self.max_teselas}).",
                "Ajustable con CATASTRO_MAX_TESELAS y CATASTRO_TESELA_M.",
            )
        if len(teselas) == 1:
            return self.consultar_bbox(teselas[0])
        with ThreadPoolExecutor(max_workers=min(self.concurrencia, len(teselas))) as hilos:
            respuestas = list(hilos.map(self.consultar_bbox, teselas))
        return combinar(respuestas)

    def _pedir(self, parametros: dict[str, str]) -> RespuestaCatastro:
        try:
            respuesta = self._http.get(self.url, params=parametros)
        except httpx.ConnectTimeout as error:
            # En Windows, un puerto cerrado tampoco contesta enseguida: acaba aquí.
            return _fallida(
                "No se ha podido conectar con el Catastro: el servicio no contesta.",
                f"{type(error).__name__} ({self.timeout_s:g} s) en {self.url}",
            )
        except httpx.TimeoutException as error:
            return _fallida(
                f"El Catastro ha tardado demasiado en responder (más de {self.timeout_s:g} segundos).",
                f"{type(error).__name__} en {self.url}",
            )
        except (httpx.InvalidURL, httpx.UnsupportedProtocol) as error:
            return _fallida(
                "La dirección configurada para el Catastro no es válida.",
                f"CATASTRO_WFS_URL={self.url!r}: {error}",
            )
        except httpx.HTTPError as error:
            return _fallida(
                "No se ha podido conectar con el Catastro.",
                f"{type(error).__name__} en {self.url}: {error}",
            )
        return interpretar_respuesta(respuesta.status_code, respuesta.content)
