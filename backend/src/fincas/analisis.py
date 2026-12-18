"""Análisis de una finca: validación, superficie y cruce con las parcelas del Catastro."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime

import numpy as np
import shapely
from pyproj import CRS
from shapely.geometry.base import BaseGeometry

from .catastro import ClienteCatastro, ParcelaCatastro, RespuestaCatastro
from .errores import EntradaNoValida
from .geometria import leer_wkt, motivo_no_valida
from .proyecciones import (
    Transformacion,
    a_utm,
    epsg_utm,
    huso_utm,
    leer_crs,
    nombre_crs,
    pasar_a_etrs89,
    superficie_geodesica_m2,
)

#: Una parcela que comparte con la finca menos de 1 m² no se lista: o solo comparten un linde
#: (ruido numérico) o es una astilla entre dos lindes digitalizados casi en el mismo sitio (la
#: cartografía catastral rústica es precisa al metro, más o menos). Con 4 decimales saldría
#: como «0,0000 ha». Tampoco si la parte común tiene menos de 10 cm de anchura media: a lo
#: largo de un linde largo, una astilla de 2 cm pasa de 1 m² (en Tenerife, 1,12 m²). En fincas
#: diminutas los dos umbrales bajan al 1 % de la finca (de su superficie y de su anchura
#: media), para no dejarlas sin parcelas.
SUPERFICIE_MINIMA_M2 = 1.0
ANCHURA_MINIMA_M = 0.1
FRACCION_MINIMA = 0.01


@dataclass(frozen=True)
class FincaPreparada:
    """Finca validada y transformada, todavía sin consultar el Catastro."""

    crs: CRS
    geometria_etrs89: BaseGeometry
    huso: int
    geometria_utm: BaseGeometry
    superficie_m2: float
    superficie_geodesica_m2: float
    transformacion: Transformacion

    @property
    def crs_nombre(self) -> str:
        return nombre_crs(self.crs)

    @property
    def superficie_ha(self) -> float:
        return self.superficie_m2 / 10_000


@dataclass(frozen=True)
class ParcelaEnFinca:
    refcat: str
    superficie_dentro_m2: float
    pct_finca: float
    pct_parcela: float
    #: Superficie de la parcela entera calculada con su geometría (mismo método que la finca).
    superficie_parcela_m2: float
    #: Superficie que declara el Catastro (``cp:areaValue``).
    superficie_catastro_m2: float | None
    geometria_dentro: BaseGeometry
    geometria_parcela: BaseGeometry
    geometria_catastro_reparada: bool = False

    @property
    def ha_dentro(self) -> float:
        return self.superficie_dentro_m2 / 10_000


@dataclass(frozen=True)
class CapaCatastro:
    estado: str
    motivo: str | None
    detalle: str | None
    parcelas: tuple[ParcelaEnFinca, ...] = ()
    consultada_en: datetime = field(default_factory=lambda: datetime.now(UTC))
    peticiones: int = 0

    @property
    def suma_pct_finca(self) -> float | None:
        if self.estado != "ok":
            return None
        return sum(p.pct_finca for p in self.parcelas)


def preparar_finca(wkt: str | None, crs: str | None) -> FincaPreparada:
    """Valida la entrada y calcula la superficie. No consulta el Catastro.

    Se comprueban por separado el sistema de coordenadas y la geometría para explicar
    todos los problemas a la vez. Lanza :class:`EntradaNoValida`.
    """
    motivos: list[str] = []
    crs_leido = None
    geometria = None
    try:
        crs_leido = leer_crs(crs)
    except EntradaNoValida as error:
        motivos.extend(error.motivos)
    try:
        geometria = leer_wkt(wkt)
    except EntradaNoValida as error:
        motivos.extend(error.motivos)
    else:
        problema = motivo_no_valida(geometria)
        if problema:
            motivos.append(problema)
    if motivos or crs_leido is None or geometria is None:
        raise EntradaNoValida(motivos)

    geometria_etrs89, transformacion = pasar_a_etrs89(geometria, crs_leido)
    huso = huso_utm(geometria_etrs89.centroid.x)
    geometria_utm = a_utm(geometria_etrs89, huso)
    if not shapely.is_valid(geometria_utm):
        raise EntradaNoValida(
            "La geometría deja de ser válida al pasarla a ETRS89: tiene zonas casi sin anchura. "
            "Revisa los vértices muy próximos entre sí."
        )
    return FincaPreparada(
        crs=crs_leido,
        geometria_etrs89=geometria_etrs89,
        huso=huso,
        geometria_utm=geometria_utm,
        superficie_m2=float(geometria_utm.area),
        superficie_geodesica_m2=superficie_geodesica_m2(geometria_etrs89),
        transformacion=transformacion,
    )


def consultar_catastro(finca: FincaPreparada, cliente: ClienteCatastro) -> CapaCatastro:
    """Pide al Catastro las parcelas que tocan la finca y las recorta con su polígono."""
    minx, miny, maxx, maxy = finca.geometria_utm.bounds
    respuesta = cliente.parcelas_en(finca.geometria_etrs89, maxx - minx, maxy - miny)
    return capa_desde_respuesta(finca, respuesta)


def capa_desde_respuesta(finca: FincaPreparada, respuesta: RespuestaCatastro) -> CapaCatastro:
    if respuesta.estado != "ok":
        return CapaCatastro(
            respuesta.estado, respuesta.motivo, respuesta.detalle, peticiones=respuesta.peticiones
        )
    parcelas = recortar_parcelas(finca, respuesta.parcelas)
    if not parcelas:
        return CapaCatastro(
            "vacio",
            "El Catastro tiene parcelas cerca, pero ninguna cae dentro de la finca.",
            f"{len(respuesta.parcelas)} parcelas en la envolvente, ninguna dentro del polígono",
            peticiones=respuesta.peticiones,
        )
    return CapaCatastro("ok", None, None, tuple(parcelas), peticiones=respuesta.peticiones)


def recortar_parcelas(
    finca: FincaPreparada, parcelas: tuple[ParcelaCatastro, ...] | list[ParcelaCatastro]
) -> list[ParcelaEnFinca]:
    """Recorta cada parcela con el polígono exacto de la finca (no con su rectángulo).

    Todo se mide en el huso UTM de la finca: la parte común, la finca y la parcela entera,
    para que los porcentajes salgan de superficies comparables.
    """
    finca_utm = finca.geometria_utm
    shapely.prepare(finca_utm)
    umbral = min(SUPERFICIE_MINIMA_M2, FRACCION_MINIMA * finca.superficie_m2)
    umbral_anchura = min(ANCHURA_MINIMA_M, FRACCION_MINIMA * _anchura_media_m(finca_utm))
    resultado = []
    for parcela in parcelas:
        parcela_utm = a_utm(parcela.geometria, finca.huso)
        if not finca_utm.intersects(parcela_utm):
            continue
        dentro_utm = _solo_poligonos(shapely.intersection(finca_utm, parcela_utm))
        superficie_dentro = float(dentro_utm.area)
        if superficie_dentro < umbral or _anchura_media_m(dentro_utm) < umbral_anchura:
            continue  # solo comparten un linde o una astilla
        superficie_parcela = float(parcela_utm.area)
        resultado.append(
            ParcelaEnFinca(
                refcat=parcela.refcat,
                superficie_dentro_m2=superficie_dentro,
                pct_finca=superficie_dentro / finca.superficie_m2 * 100,
                pct_parcela=superficie_dentro / superficie_parcela * 100,
                superficie_parcela_m2=superficie_parcela,
                superficie_catastro_m2=parcela.superficie_catastro_m2,
                geometria_dentro=_solo_poligonos(
                    shapely.intersection(finca.geometria_etrs89, parcela.geometria)
                ),
                geometria_parcela=parcela.geometria,
                geometria_catastro_reparada=parcela.geometria_reparada,
            )
        )
    resultado.sort(key=lambda p: (-p.superficie_dentro_m2, p.refcat))
    return resultado


def superficie_parcela_m2(parcela: ParcelaCatastro) -> tuple[float, int]:
    """Superficie de una parcela suelta en el huso UTM donde cae (y el huso usado)."""
    huso = huso_utm(parcela.geometria.centroid.x)
    return float(a_utm(parcela.geometria, huso).area), huso


def a_geojson(geometria: BaseGeometry, decimales: int = 7) -> dict:
    """GeoJSON en grados (x = longitud), redondeado a ~1 cm solo para la salida."""
    redondeada = shapely.transform(geometria, lambda c: np.round(c, decimales))
    return json.loads(shapely.to_geojson(redondeada))


def _anchura_media_m(geometria: BaseGeometry) -> float:
    """2 · superficie / perímetro: en una tira larga, su ancho; en un cuadrado, medio lado."""
    perimetro = geometria.length
    return 2 * geometria.area / perimetro if perimetro else 0.0


def _solo_poligonos(geometria: BaseGeometry) -> BaseGeometry:
    """La intersección puede traer líneas o puntos sueltos (lindes compartidos): fuera."""
    partes = [p for p in shapely.get_parts(geometria) if p.geom_type in ("Polygon", "MultiPolygon")]
    if not partes:
        return shapely.MultiPolygon()
    return shapely.union_all(partes)


__all__ = [
    "CapaCatastro",
    "FincaPreparada",
    "ParcelaEnFinca",
    "a_geojson",
    "capa_desde_respuesta",
    "consultar_catastro",
    "epsg_utm",
    "preparar_finca",
    "recortar_parcelas",
    "superficie_parcela_m2",
]
