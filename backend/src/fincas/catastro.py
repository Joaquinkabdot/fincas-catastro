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

import dataclasses
import math
import re
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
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

#: Mensajes del Catastro que no dicen nada a quien usa la aplicación (p. ej. «ORA-12541»).
_RE_ERROR_TECNICO = re.compile(r"ORA-\d|exception|java\.|\bsql|traceback", re.IGNORECASE)

#: Una tesela puede medir hasta un 1 % más que ``lado_m``: así una finca que mide justo un
#: múltiplo del lado (1.500,01 m con teselas de 500 m) no se parte en una fila más.
HOLGURA_TESELA = 0.01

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
        raiz = fromstring(_decodificar(cuerpo))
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
        if not texto or _RE_ERROR_TECNICO.search(texto):
            motivo = (
                "El Catastro ha devuelto un error interno. Suele ser pasajero: vuelve a intentarlo."
            )
        else:
            motivo = f"El Catastro ha devuelto un error: «{texto[:200]}»."
        return _fallida(motivo, f"ExceptionReport: {texto or _resumen(cuerpo)}")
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
    return RespuestaCatastro("ok", unir_repetidas(parcelas))


def unir_repetidas(parcelas: Iterable[ParcelaCatastro]) -> tuple[ParcelaCatastro, ...]:
    """Una parcela por referencia catastral, para no contarla dos veces.

    Una parcela grande sale entera en cada tesela que toca. Si llegase la misma referencia
    con trozos distintos, se unen en vez de quedarse con uno y perder el otro.
    """
    unicas: dict[str, ParcelaCatastro] = {}
    for parcela in parcelas:
        anterior = unicas.get(parcela.refcat)
        if anterior is None:
            unicas[parcela.refcat] = parcela
        elif not anterior.geometria.equals(parcela.geometria):
            unicas[parcela.refcat] = dataclasses.replace(
                anterior,
                geometria=shapely.union_all([anterior.geometria, parcela.geometria]),
                geometria_reparada=anterior.geometria_reparada or parcela.geometria_reparada,
            )
    return tuple(unicas.values())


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
    latitudes, longitudes = numeros[:, 0], numeros[:, 1]
    if not (
        np.isfinite(numeros).all()
        and (np.abs(latitudes) <= 90).all()
        and (np.abs(longitudes) <= 180).all()
    ):
        raise ValueError(f"{refcat}: coordenadas fuera de rango")
    return list(zip(longitudes.tolist(), latitudes.tolist(), strict=True))


def _decodificar(cuerpo: bytes) -> str | bytes:
    """El texto del XML, leído con la codificación que de verdad trae.

    El Catastro declara ``encoding="ISO-8859-1"`` en el XML, pero los bytes van en UTF-8 (lo
    dice su cabecera HTTP y se ve en las tildes de sus comentarios: «precisión» llega como
    ``c3 b3``). Si se dejase decidir a la declaración, un texto con tildes saldría como
    «ParÃ¡metro». Si el cuerpo es UTF-8 válido se lee como UTF-8 (un texto en ISO-8859-1 con
    tildes casi nunca lo es); si no, se devuelven los bytes y decide la declaración.
    """
    try:
        return cuerpo.decode("utf-8-sig")  # al leer texto, expat ignora la declaración
    except UnicodeDecodeError:
        return cuerpo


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
    geometria_etrs89: BaseGeometry,
    ancho_m: float,
    alto_m: float,
    lado_m: float,
    maximo: int | None = None,
) -> list[Tesela] | None:
    """Divide la envolvente de la finca en teselas de unos ``lado_m`` de lado.

    Solo se devuelven las teselas que comparten superficie con la finca: en una finca con
    forma de L no se pregunta por la esquina vacía, ni por las celdas que solo rozan su
    borde. Toda parcela que se solapa con la finca se solapa con alguna de esas teselas,
    así que no se pierde ninguna.

    Las celdas se buscan partiendo la envolvente por la mitad una y otra vez y descartando
    los bloques que no comparten superficie con la finca: el coste depende de las teselas
    útiles, no del tamaño de la envolvente (dos parcelas en extremos opuestos de España son
    un puñado de teselas, no millones de celdas). Con ``maximo``, devuelve ``None`` en cuanto
    harían falta más.
    """
    oeste, sur, este, norte = geometria_etrs89.bounds
    columnas, filas = _divisiones(ancho_m, lado_m), _divisiones(alto_m, lado_m)
    xs = np.linspace(oeste, este, columnas + 1)
    ys = np.linspace(sur, norte, filas + 1)
    shapely.prepare(geometria_etrs89)  # acelera las comprobaciones; no cambia la geometría
    teselas: list[Tesela] = []
    pendientes = [(0, columnas, 0, filas)]  # bloques de celdas: columnas [c0, c1), filas [f0, f1)
    while pendientes:
        c0, c1, f0, f1 = pendientes.pop()
        bloque = shapely.box(xs[c0], ys[f0], xs[c1], ys[f1])
        # Interesa si comparte superficie con la finca, no si solo roza su borde.
        if not geometria_etrs89.intersects(bloque) or geometria_etrs89.touches(bloque):
            continue
        if c1 - c0 == 1 and f1 - f0 == 1:
            teselas.append((float(ys[f0]), float(xs[c0]), float(ys[f1]), float(xs[c1])))
            if maximo is not None and len(teselas) > maximo:
                return None
        elif c1 - c0 >= f1 - f0:
            mitad = (c0 + c1) // 2
            pendientes += [(c0, mitad, f0, f1), (mitad, c1, f0, f1)]
        else:
            mitad = (f0 + f1) // 2
            pendientes += [(c0, c1, f0, mitad), (c0, c1, mitad, f1)]
    return sorted(teselas, key=lambda t: (t[1], t[0]))  # por columnas, de oeste a este


def _divisiones(longitud_m: float, lado_m: float) -> int:
    return max(1, math.ceil(longitud_m / lado_m - HOLGURA_TESELA))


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
    parcelas = unir_repetidas(p for respuesta in respuestas for p in respuesta.parcelas)
    if not parcelas:
        return RespuestaCatastro("vacio", motivo=MOTIVO_SIN_PARCELAS, peticiones=total)
    return RespuestaCatastro("ok", parcelas, peticiones=total)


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
        teselas = calcular_teselas(
            geometria_etrs89, ancho_m, alto_m, self.tesela_m, maximo=self.max_teselas
        )
        if teselas is None:
            return _fallida(
                "La finca es demasiado grande para consultarla al Catastro: harían falta más de "
                f"{self.max_teselas} consultas por zonas de {self.tesela_m:g} m de lado.",
                "Ajustable con CATASTRO_MAX_TESELAS y CATASTRO_TESELA_M.",
            )
        if not teselas:  # no pasa con un polígono válido con superficie; por si acaso
            return RespuestaCatastro("vacio", motivo=MOTIVO_SIN_PARCELAS, peticiones=0)
        if len(teselas) == 1:
            return self.consultar_bbox(teselas[0])
        return self._consultar_teselas(teselas)

    def _consultar_teselas(self, teselas: list[Tesela]) -> RespuestaCatastro:
        """Consulta las teselas en paralelo y no espera al resto en cuanto falla una.

        Si una falla, la capa entera es «fallida» (el resultado estaría incompleto). Sin cortar
        ahí, con el Catastro caído cada tanda de consultas agotaría su espera: 16 teselas de 4
        en 4 eran 80 s en vez de 20 s.
        """
        respuestas: list[RespuestaCatastro] = [RespuestaCatastro("vacio")] * len(teselas)
        hilos = ThreadPoolExecutor(max_workers=min(self.concurrencia, len(teselas)))
        futuros = {hilos.submit(self.consultar_bbox, t): i for i, t in enumerate(teselas)}
        fallo = None
        try:
            for futuro in as_completed(futuros):
                respuesta = futuro.result()
                if respuesta.estado == "fallida":
                    fallo = respuesta
                    break
                respuestas[futuros[futuro]] = respuesta
        finally:
            # Las que siguen en marcha acaban solas, cada una con su límite de tiempo.
            hilos.shutdown(wait=False, cancel_futures=True)
        if fallo is None:
            return combinar(respuestas)
        lanzadas = sum(not futuro.cancelled() for futuro in futuros)
        return RespuestaCatastro(
            "fallida",
            motivo=f"{fallo.motivo} Ha fallado una de las {len(teselas)} consultas por zonas.",
            detalle=fallo.detalle,
            peticiones=lanzadas,
        )

    def _pedir(self, parametros: dict[str, str]) -> RespuestaCatastro:
        """Una petición al WFS.

        ``timeout_s`` es la espera máxima para conectar y para cada lectura (como en httpx),
        no un plazo total: una respuesta grande que llega despacio pero sin pararse no se
        corta, porque en una zona urbana densa eso es legítimo.
        """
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
        except (httpx.RemoteProtocolError, httpx.ReadError) as error:
            return _fallida(
                "La conexión con el Catastro se cortó antes de recibir la respuesta completa.",
                f"{type(error).__name__} en {self.url}: {error}",
            )
        except httpx.DecodingError as error:
            return _fallida(
                "El Catastro ha devuelto una respuesta que no se puede leer (datos dañados).",
                f"{type(error).__name__} en {self.url}: {error}",
            )
        except httpx.HTTPError as error:
            return _fallida(
                "No se ha podido conectar con el Catastro.",
                f"{type(error).__name__} en {self.url}: {error}",
            )
        return interpretar_respuesta(respuesta.status_code, respuesta.content)
