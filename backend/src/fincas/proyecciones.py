"""Sistemas de coordenadas: lectura del CRS, paso a ETRS89, huso UTM y superficies.

Decisiones clave (detalladas en el README):

* Para pasar de cualquier CRS a ETRS89 (EPSG:4258) se usa la **mejor transformación
  disponible para la zona de la finca**: ``TransformerGroup`` con área de interés. Sin área
  de interés, la primera candidata para ED50 → ETRS89 es la de Francia, no la de España.
* La rejilla NTv2 del IGN (``datos_proj/es_ign_SPED2ETV2.tif``) viene con el paquete, así que
  para ED50 en la Península y Baleares se usa «ED50 to ETRS89 (12)», con 0,2 m de exactitud.
  En Cataluña hay una mejor, la del ICGC (0,05 m), pero solo está definida entre sistemas
  proyectados (ED50 / UTM 31N → ETRS89 / UTM 31N): por eso, cuando PROJ avisa de que hay algo
  mejor que lo disponible, se prueba también el camino por la proyección UTM.
* PROJ falla a veces si varios hilos transforman a la vez con rejilla, así que todo su uso en
  este módulo va con un cerrojo (ver ``_CERROJO_PROJ``).
* En Canarias el sistema oficial es REGCAN95: ETRS89 no está definido allí y PROJ no tiene
  transformación entre ambos. Se transforma a REGCAN95 y se toma como ETRS89, igual que hace el
  Catastro, que publica Canarias con el código de ETRS89 (EPSG:4258). Los dos usan el elipsoide
  GRS80 y EPSG da ambos por iguales a WGS 84 con 1 m de exactitud.
* La superficie se mide en la proyección ETRS89 / UTM del huso donde cae el terreno
  (EPSG:25828 a 25831) y se contrasta con la superficie geodésica sobre el elipsoide GRS80.
"""

from __future__ import annotations

import functools
import math
import os
import re
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pyproj
import shapely
from pyproj import CRS, Geod, Transformer
from pyproj.aoi import AreaOfInterest
from pyproj.exceptions import CRSError, ProjError
from pyproj.transformer import TransformerGroup
from shapely.geometry.base import BaseGeometry

from .errores import EntradaNoValida

DIR_REJILLAS = Path(__file__).resolve().parent / "datos_proj"

ETRS89 = CRS.from_epsg(4258)
REGCAN95 = CRS.from_epsg(4081)
GEOD_GRS80 = Geod(ellps="GRS80")

#: Husos UTM de España: 28 (Canarias) a 31 (Cataluña y Baleares).
HUSO_MIN, HUSO_MAX = 28, 31

#: Envolventes de España en ETRS89 (lon_min, lat_min, lon_max, lat_max), con algo de margen.
ENVOLVENTE_PENINSULA = (-9.6, 35.0, 4.6, 44.0)  # con Baleares, Ceuta, Melilla y las plazas
ENVOLVENTE_CANARIAS = (-18.5, 27.4, -13.2, 29.6)
ENVOLVENTES_ESPANA = (ENVOLVENTE_PENINSULA, ENVOLVENTE_CANARIAS)

#: Exactitud con la que se toman como iguales ETRS89 y REGCAN95 en Canarias: la que da EPSG
#: a «ETRS89 to WGS 84 (1)» y a «REGCAN95 to WGS 84 (1)», que no mueven las coordenadas.
PRECISION_ETRS89_IGUAL_REGCAN95_M = 1.0

#: Al transformar, se añaden vértices a los lados más largos que esto (en metros) para que
#: un lado recto en el sistema de origen siga su trazado real en el de destino.
DENSIFICAR_CADA_M = 50.0

MENSAJE_SIN_CRS = (
    "No se indica el sistema de coordenadas (CRS). No lo suponemos: si nos equivocamos, la "
    "finca se desplaza cientos de metros y se cruza con parcelas que no son. Indícalo con su "
    "código EPSG, por ejemplo «EPSG:23030» (ED50, huso 30) o «EPSG:25830» (ETRS89, huso 30)."
)

_RE_SOLO_CODIGO = re.compile(r"^\d{4,6}$")

#: Lo que PROJ añade al nombre de una transformación porque los ejes van en orden x, y
#: (``always_xy``). No cambia la transformación, y cada versión de PROJ lo escribe distinto:
#: «+ axis order change (2D)» con pyproj 3.7 (Python 3.11) y «(with axis order normalized for
#: visualization)» con pyproj 3.8.
_RE_ORDEN_DE_EJES = re.compile(
    r"\s*\(with axis order normalized for visualization\)"
    r"|\s*\+\s*axis order change \([^)]*\)"
    r"|^axis order change \([^)]*\)\s*\+\s*"
)

#: PROJ no aguanta varios hilos a la vez aunque pyproj dé a cada hilo su propio contexto:
#: mientras un hilo crea transformaciones, otro que lee la rejilla NTv2 falla a veces con
#: «hgridshift: could not find required grid(s)». En una prueba con 8 hilos falló 1 de cada
#: 5 transformaciones de ED50 (unas daban error y otras caían en silencio en una de 1,5 m);
#: con el cerrojo alrededor de crear *y* de usar las transformaciones, ninguna. Transformar
#: una finca son milisegundos, así que se serializa todo el uso de PROJ de este módulo.
_CERROJO_PROJ = threading.RLock()


def _con_cerrojo_proj(funcion):
    @functools.wraps(funcion)
    def envoltura(*args, **kwargs):
        with _CERROJO_PROJ:
            return funcion(*args, **kwargs)

    return envoltura


def _registrar_rejillas() -> None:
    """Añade al buscador de PROJ las rejillas que vienen con el paquete."""
    actuales = pyproj.datadir.get_data_dir().split(os.pathsep)
    if str(DIR_REJILLAS) not in actuales:
        pyproj.datadir.append_data_dir(str(DIR_REJILLAS))


_registrar_rejillas()


# ---------------------------------------------------------------------------
# Sistema de coordenadas de entrada
# ---------------------------------------------------------------------------


def leer_crs(texto: str | None) -> CRS:
    """Interpreta el CRS indicado por el usuario o lanza :class:`EntradaNoValida`."""
    if texto is None or not str(texto).strip():
        raise EntradaNoValida(MENSAJE_SIN_CRS)
    texto = str(texto).strip()
    if len(texto) > 5000:
        raise EntradaNoValida("El sistema de coordenadas indicado es demasiado largo.")
    entrada = f"EPSG:{texto}" if _RE_SOLO_CODIGO.match(texto) else texto
    try:
        crs = CRS.from_user_input(entrada)
    except CRSError as error:
        raise EntradaNoValida(
            f"No reconocemos el sistema de coordenadas «{texto}». Indícalo con su código "
            "EPSG, por ejemplo «EPSG:25830»."
        ) from error
    if crs.is_geocentric or not (crs.is_geographic or crs.is_projected):
        raise EntradaNoValida(
            f"El sistema «{texto}» no sirve para situar una finca: tiene que ser un sistema "
            "geográfico (grados) o proyectado (metros)."
        )
    return crs


def nombre_crs(crs: CRS) -> str:
    """Código corto (``EPSG:23030``) si lo tiene; si no, el nombre del CRS."""
    autoridad = crs.to_authority()
    return f"{autoridad[0]}:{autoridad[1]}" if autoridad else crs.name


def nombre_transformacion(transformer: Transformer) -> str:
    """El nombre que da PROJ a la transformación, sin lo que añade por el orden de los ejes.

    Así el nombre es el mismo con cualquier versión de PROJ.
    """
    nombre = _RE_ORDEN_DE_EJES.sub("", transformer.description).strip()
    return nombre or transformer.description


# ---------------------------------------------------------------------------
# Paso a ETRS89
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Transformacion:
    """Qué transformación se usó para llevar la finca a ETRS89 y con qué exactitud."""

    descripcion: str
    precision_m: float | None
    mejor_posible: bool
    no_disponible: str | None = None

    def como_dict(self) -> dict:
        return {
            "descripcion": self.descripcion,
            "precision_m": self.precision_m,
            "mejor_posible": self.mejor_posible,
            "no_disponible": self.no_disponible,
        }


#: Una transformación candidata: el ``Transformer``, su puesto en el grupo, el grupo y, si va
#: a ETRS89 / UTM en vez de a grados, el huso de esa proyección (hay que deshacerla después).
_Candidata = tuple[Transformer, int, TransformerGroup, int | None]


@_con_cerrojo_proj
def pasar_a_etrs89(
    geometria: BaseGeometry, crs: CRS, densificar_m: float | None = DENSIFICAR_CADA_M
) -> tuple[BaseGeometry, Transformacion]:
    """Lleva la geometría a ETRS89 en grados (x = longitud, y = latitud).

    Las coordenadas de entrada se leen siempre como (x, y): este y norte en un sistema
    proyectado, longitud y latitud en uno geográfico, como en WKT, GeoJSON o PostGIS.
    Con ``densificar_m=None`` no se añaden vértices (útil para comparar vértice a vértice).

    En Canarias el resultado está en REGCAN95, que se trata como ETRS89 (ver arriba).
    """
    _comprobar_rango_si_grados(geometria, crs)
    envolvente = _envolvente_aproximada(geometria, crs)
    _comprobar_en_espana(envolvente, geometria, crs)
    oeste, sur, este, norte = envolvente
    en_canarias = _dentro(envolvente, ENVOLVENTE_CANARIAS)
    densa = geometria if densificar_m is None else _densificar(geometria, crs, densificar_m)
    if en_canarias and _mismo_datum(crs, ETRS89):
        resultado, transformacion = _etrs89_en_canarias(densa, crs)
        _comprobar_en_espana(resultado.bounds, geometria, crs)
        return resultado, transformacion

    destino = REGCAN95 if en_canarias else ETRS89
    area = AreaOfInterest(oeste, sur, este, norte)
    grupo = TransformerGroup(
        crs, destino, always_xy=True, area_of_interest=area, allow_ballpark=False
    )
    if not grupo.transformers:
        zona = "Canarias" if en_canarias else "esta zona"
        ejemplo = "EPSG:4083 o EPSG:25828" if en_canarias else "EPSG:25830"
        raise EntradaNoValida(
            f"No conocemos una transformación fiable de {nombre_crs(crs)} a ETRS89 para {zona}. "
            f"Convierte la geometría a ETRS89 (por ejemplo {ejemplo}) y vuelve a darla de alta."
        )

    candidatas: list[_Candidata] = [
        (candidata, posicion, grupo, None) for posicion, candidata in enumerate(grupo.transformers)
    ]
    if not en_canarias and not grupo.best_available:
        candidatas = _camino_por_utm(crs, area, huso_utm((oeste + este) / 2), grupo) + candidatas

    sin_cambio_de_datum = _mismo_datum(crs, destino)
    for candidata, posicion, origen, huso_intermedio in candidatas:
        try:
            resultado = transformar(densa, candidata)
            if huso_intermedio is not None:
                resultado = desde_utm(resultado, huso_intermedio)  # exacta: solo deshace UTM
        except ProjError:
            continue  # p. ej. un vértice queda fuera de la rejilla: se prueba la siguiente
        descripcion = nombre_transformacion(candidata)
        if huso_intermedio is not None:
            descripcion += f" + Inverse of UTM zone {huso_intermedio}N"
        transformacion = Transformacion(
            descripcion=descripcion,
            # Sin cambio de datum (p. ej. desde EPSG:25830) solo se deshace la proyección: exacta.
            precision_m=0.0 if sin_cambio_de_datum else _precision(candidata.accuracy),
            mejor_posible=origen.best_available and posicion == 0,
            no_disponible=_no_disponible(origen),
        )
        _comprobar_en_espana(resultado.bounds, geometria, crs)
        return resultado, transformacion

    raise EntradaNoValida(
        f"No se pudieron transformar las coordenadas desde {nombre_crs(crs)} a ETRS89. "
        "Revisa que el sistema de coordenadas sea el correcto."
    )


def _camino_por_utm(
    crs: CRS, area: AreaOfInterest, huso: int, grupo: TransformerGroup
) -> list[_Candidata]:
    """Candidatas hacia ETRS89 / UTM del huso, si la mejor es más exacta que la de ``grupo``.

    Algunas transformaciones solo están definidas entre sistemas proyectados: la del ICGC para
    ED50 en Cataluña (EPSG:5166, 0,05 m) va de ED50 / UTM 31N a ETRS89 / UTM 31N y no sale en el
    grupo hacia ETRS89 en grados, donde lo mejor disponible es la rejilla del IGN (0,2 m).
    """
    por_utm = TransformerGroup(
        crs,
        CRS.from_epsg(epsg_utm(huso)),
        always_xy=True,
        area_of_interest=area,
        allow_ballpark=False,
    )
    if not por_utm.transformers:
        return []
    if _exactitud(por_utm.transformers[0]) >= _exactitud(grupo.transformers[0]):
        return []  # empate: se queda el camino directo, el de siempre
    return [
        (candidata, posicion, por_utm, huso)
        for posicion, candidata in enumerate(por_utm.transformers)
    ]


def _exactitud(transformer: Transformer) -> float:
    """Exactitud en metros; la desconocida cuenta como la peor."""
    precision = _precision(transformer.accuracy)
    return math.inf if precision is None else precision


def _no_disponible(grupo: TransformerGroup) -> str | None:
    """La transformación mejor que la elegida que no se puede usar, y qué le falta."""
    if grupo.best_available or not grupo.unavailable_operations:
        return None
    operacion = grupo.unavailable_operations[0]
    rejillas = ", ".join(r.short_name for r in operacion.grids if not r.available)
    return f"{operacion.name} (falta {rejillas or 'un recurso'})"


def _etrs89_en_canarias(geometria: BaseGeometry, crs: CRS) -> tuple[BaseGeometry, Transformacion]:
    """ETRS89 en Canarias: solo se deshace la proyección y se toma como REGCAN95."""
    transformer = Transformer.from_crs(crs, ETRS89, always_xy=True)
    try:
        resultado = transformar(geometria, transformer)
    except ProjError as error:
        raise EntradaNoValida(
            f"No se pudieron transformar las coordenadas desde {nombre_crs(crs)} a ETRS89. "
            "Revisa que el sistema de coordenadas sea el correcto."
        ) from error
    return resultado, Transformacion(
        descripcion=(
            f"{nombre_transformacion(transformer)}. En Canarias ETRS89 se toma como REGCAN95, "
            "el sistema oficial allí, igual que hace el Catastro."
        ),
        precision_m=PRECISION_ETRS89_IGUAL_REGCAN95_M,
        mejor_posible=True,
    )


def _mismo_datum(crs: CRS, geografico: CRS) -> bool:
    """True si ``crs`` usa el mismo sistema geodésico que ``geografico`` (sin cambio de datum)."""
    base = crs.geodetic_crs
    if base is None or base.datum is None or geografico.datum is None:
        return False
    return base.datum == geografico.datum  # pyproj compara si son equivalentes


def _dentro(envolvente: tuple[float, float, float, float], zona: tuple) -> bool:
    oeste, sur, este, norte = envolvente
    lon_min, lat_min, lon_max, lat_max = zona
    return oeste >= lon_min and este <= lon_max and sur >= lat_min and norte <= lat_max


@_con_cerrojo_proj
def transformar(geometria: BaseGeometry, transformer: Transformer) -> BaseGeometry:
    """Aplica un ``Transformer`` (con ``always_xy``) a todos los vértices.

    Lanza ``ProjError`` si algún vértice no se puede transformar.
    """

    def _aplicar(coordenadas: np.ndarray) -> np.ndarray:
        x, y = transformer.transform(coordenadas[:, 0], coordenadas[:, 1], errcheck=True)
        return np.column_stack((x, y))

    resultado = shapely.transform(geometria, _aplicar)
    if not np.isfinite(shapely.get_coordinates(resultado)).all():
        raise ProjError("coordenadas no finitas tras transformar")
    return resultado


def _precision(exactitud: float | None) -> float | None:
    if exactitud is None or exactitud < 0:
        return None  # PROJ usa -1 para «desconocida»
    return float(exactitud)


def _densificar(geometria: BaseGeometry, crs: CRS, cada_m: float) -> BaseGeometry:
    if crs.is_geographic:
        paso = cada_m / 111_000.0  # un grado de latitud son unos 111 km
    else:
        metros_por_unidad = crs.axis_info[0].unit_conversion_factor if crs.axis_info else 1.0
        paso = cada_m / (metros_por_unidad or 1.0)
    return shapely.segmentize(geometria, paso)


def _comprobar_rango_si_grados(geometria: BaseGeometry, crs: CRS) -> None:
    if not crs.is_geographic:
        return
    minx, miny, maxx, maxy = geometria.bounds
    if minx < -180 or maxx > 180 or miny < -90 or maxy > 90:
        raise EntradaNoValida(
            f"El sistema indicado ({nombre_crs(crs)}) va en grados, pero las coordenadas no "
            "parecen grados (la longitud va de -180 a 180 y la latitud de -90 a 90). "
            "¿Seguro que el sistema de coordenadas es el correcto?"
        )


def _envolvente_aproximada(geometria: BaseGeometry, crs: CRS) -> tuple[float, float, float, float]:
    """Envolvente en grados ETRS89 para elegir la transformación (cualquier método vale aquí)."""
    sin_sentido = (
        f"Las coordenadas no tienen sentido en el sistema {nombre_crs(crs)}. "
        "Revisa que el sistema de coordenadas sea el correcto."
    )
    try:
        envolvente = _envolvente_en_etrs89(geometria.bounds, crs)
    except ProjError as error:
        raise EntradaNoValida(_ejes_al_reves(geometria, crs) or sin_sentido) from error
    if not np.isfinite(envolvente).all():
        raise EntradaNoValida(_ejes_al_reves(geometria, crs) or sin_sentido)
    return envolvente


def _envolvente_en_etrs89(
    limites: tuple[float, ...], crs: CRS
) -> tuple[float, float, float, float]:
    transformer = Transformer.from_crs(crs, ETRS89, always_xy=True)
    return transformer.transform_bounds(*limites, densify_pts=21, errcheck=True)


def _en_espana(envolvente: tuple[float, float, float, float]) -> bool:
    return any(_dentro(envolvente, zona) for zona in ENVOLVENTES_ESPANA)


def _comprobar_en_espana(
    envolvente: tuple[float, float, float, float], geometria: BaseGeometry, crs: CRS
) -> None:
    """Rechaza la finca si queda fuera del rectángulo de la Península o del de Canarias.

    Es una comprobación gruesa, para pillar sistemas o husos equivocados que mandan la finca
    lejos: lo que cae en Portugal, Andorra o el mar cercano pasa, y el Catastro contesta que
    allí no tiene parcelas.
    """
    if _en_espana(envolvente):
        return
    al_reves = _ejes_al_reves(geometria, crs)
    if al_reves:
        raise EntradaNoValida(al_reves)
    oeste, sur, este, norte = envolvente
    pista = (
        " Si son grados, el orden es longitud y después latitud."
        if crs.is_geographic
        else " Un sistema equivocado (o el huso equivocado) desplaza la finca a otro lugar."
    )
    raise EntradaNoValida(
        f"Con el sistema {nombre_crs(crs)} la finca queda fuera de España "
        f"(cerca de latitud {(sur + norte) / 2:.4f}, longitud {(oeste + este) / 2:.4f}). "
        f"Revisa que el sistema de coordenadas sea el correcto.{pista}"
    )


def _ejes_al_reves(geometria: BaseGeometry, crs: CRS) -> str | None:
    """Si con x e y intercambiadas la finca cae en España, lo explica: es el error más típico."""
    minx, miny, maxx, maxy = geometria.bounds
    try:
        envolvente = _envolvente_en_etrs89((miny, minx, maxy, maxx), crs)
    except (ProjError, ValueError):
        return None
    if not (np.isfinite(envolvente).all() and _en_espana(envolvente)):
        return None
    if crs.is_geographic:
        primero, despues = "la longitud (x)", "la latitud (y)"
        orden = "latitud, longitud"
    else:
        primero, despues = "el este (x)", "el norte (y)"
        orden = "norte, este"
    return (
        f"Parece que las coordenadas están en orden {orden}: en WKT va primero {primero} y "
        f"después {despues}. Dales la vuelta y vuelve a darla de alta."
    )


# ---------------------------------------------------------------------------
# Huso UTM y superficies
# ---------------------------------------------------------------------------


def huso_utm(longitud: float) -> int:
    """Huso UTM de una longitud, limitado a los husos de España (28-31).

    El oeste de El Hierro cae técnicamente en el huso 27, pero toda Canarias se trabaja
    oficialmente en el 28.
    """
    huso = math.floor((longitud + 180.0) / 6.0) + 1
    return min(max(huso, HUSO_MIN), HUSO_MAX)


def epsg_utm(huso: int) -> int:
    """Código EPSG de ETRS89 / UTM para el huso (25828 ... 25831)."""
    return 25800 + huso


@lru_cache(maxsize=8)
def _transformer_a_utm(huso: int) -> Transformer:
    return Transformer.from_crs(ETRS89, CRS.from_epsg(epsg_utm(huso)), always_xy=True)


@lru_cache(maxsize=8)
def _transformer_desde_utm(huso: int) -> Transformer:
    return Transformer.from_crs(CRS.from_epsg(epsg_utm(huso)), ETRS89, always_xy=True)


@_con_cerrojo_proj
def a_utm(geometria_etrs89: BaseGeometry, huso: int) -> BaseGeometry:
    """Proyecta una geometría en grados ETRS89 a ETRS89 / UTM del huso (sin cambio de datum)."""
    return transformar(geometria_etrs89, _transformer_a_utm(huso))


@_con_cerrojo_proj
def desde_utm(geometria_utm: BaseGeometry, huso: int) -> BaseGeometry:
    """Inversa de :func:`a_utm`."""
    return transformar(geometria_utm, _transformer_desde_utm(huso))


def superficie_geodesica_m2(geometria_etrs89: BaseGeometry) -> float:
    """Superficie sobre el elipsoide GRS80 (huecos restados), en m².

    Se calcula anillo a anillo con valor absoluto para no depender del sentido de giro.
    """
    total = 0.0
    for parte in shapely.get_parts(geometria_etrs89):
        if parte.geom_type == "Polygon":
            total += abs(_area_anillo(parte.exterior))
            total -= sum(abs(_area_anillo(hueco)) for hueco in parte.interiors)
        elif parte.geom_type in ("MultiPolygon", "GeometryCollection"):
            total += superficie_geodesica_m2(parte)
    return total


def _area_anillo(anillo) -> float:
    longitudes, latitudes = anillo.coords.xy
    area, _perimetro = GEOD_GRS80.polygon_area_perimeter(longitudes, latitudes)
    return area
