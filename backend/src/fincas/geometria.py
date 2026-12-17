"""Lectura y validación de la geometría de una finca (WKT).

Regla de la prueba: una geometría no válida se rechaza explicando el motivo y **nunca se
repara automáticamente**, porque cualquier reparación cambia la superficie sin avisar.
"""

from __future__ import annotations

import re

import numpy as np
import shapely
from shapely.errors import GEOSException
from shapely.geometry.base import BaseGeometry

from .errores import EntradaNoValida

#: Tamaño máximo del WKT aceptado (unos 40.000 vértices): protege la API de entradas enormes.
LONGITUD_MAXIMA_WKT = 1_000_000

_TIPOS_ES = {
    "Point": "un punto",
    "MultiPoint": "varios puntos",
    "LineString": "una línea",
    "LinearRing": "un anillo",
    "MultiLineString": "varias líneas",
    "GeometryCollection": "una colección de geometrías",
}

# Motivos de GEOS (shapely.is_valid_reason) traducidos a lenguaje llano. Son todos los que
# puede dar GEOS (TopologyValidationError); el punto se añade después: «… en el punto (x, y)».
_MOTIVOS_ES = {
    "Topology Validation Error": "tiene un defecto de forma",
    "Repeated Point": "tiene vértices repetidos",
    "Self-intersection": "el límite se cruza consigo mismo",
    "Ring Self-intersection": "el límite se toca a sí mismo",
    "Too few points in geometry component": "algún contorno tiene menos de 3 vértices distintos",
    "Too few distinct points in geometry component": "algún contorno tiene menos de 3 vértices distintos",
    "Hole lies outside shell": "un hueco queda fuera del contorno exterior",
    "Holes are nested": "hay un hueco dentro de otro hueco",
    "Interior is disconnected": "los huecos parten la finca en trozos separados",
    "Nested shells": "un polígono queda dentro de otro de la misma finca",
    "Duplicate Rings": "hay contornos repetidos",
    "Invalid Coordinate": "hay coordenadas no válidas",
    "Ring is not closed": "un contorno no está cerrado (el último vértice debe repetir el primero)",
}

_RE_MOTIVO = re.compile(r"^(?P<motivo>[^\[]+?)\s*(?:\[(?P<x>\S+)\s+(?P<y>\S+)\])?$")
_RE_NO_NUMERO = re.compile(r"\b(?:nan|inf|infinity)\b", re.IGNORECASE)
MENSAJE_NO_NUMEROS = "La geometría tiene coordenadas que no son números válidos (NaN o infinito)."


def leer_wkt(texto: str | None) -> BaseGeometry:
    """Convierte el WKT en una geometría poligonal o lanza :class:`EntradaNoValida`."""
    if texto is None or not str(texto).strip():
        raise EntradaNoValida("Falta la geometría de la finca.")
    texto = str(texto).strip()
    if len(texto) > LONGITUD_MAXIMA_WKT:
        raise EntradaNoValida("La geometría es demasiado grande para procesarla.")
    if texto.upper().startswith("SRID="):
        raise EntradaNoValida(
            "Envía la geometría en WKT sin el prefijo «SRID=...;» e indica el sistema de "
            "coordenadas en el campo «crs»."
        )
    if _RE_NO_NUMERO.search(texto):
        # Antes de leerla: con NaN en el vértice de cierre GEOS diría que no está cerrada.
        raise EntradaNoValida(MENSAJE_NO_NUMEROS)
    try:
        geometria = shapely.from_wkt(texto)
    except (GEOSException, ValueError) as error:
        raise EntradaNoValida(_explicar_error_wkt(str(error))) from error
    except NotImplementedError as error:  # CURVEPOLYGON, CIRCULARSTRING, MULTISURFACE...
        raise EntradaNoValida(
            "La finca tiene que ser un polígono de lados rectos (POLYGON o MULTIPOLYGON): no "
            "admitimos geometrías con curvas como CURVEPOLYGON o CIRCULARSTRING."
        ) from error

    if geometria is None or geometria.is_empty:
        raise EntradaNoValida("La geometría está vacía: no tiene ningún vértice.")
    if geometria.geom_type not in ("Polygon", "MultiPolygon"):
        tipo = _TIPOS_ES.get(geometria.geom_type, geometria.geom_type)
        raise EntradaNoValida(
            f"La finca tiene que ser un polígono (POLYGON o MULTIPOLYGON) y has enviado {tipo}."
        )
    partes = shapely.get_parts(geometria)
    if shapely.is_empty(partes).any() or shapely.is_empty(shapely.get_rings(partes)).any():
        # GEOS las da por válidas, pero algunas operaciones (densificar) tumban el proceso.
        raise EntradaNoValida(
            "La geometría tiene un polígono o un hueco vacío («EMPTY»). Quítalo y vuelve a "
            "enviarla: cada contorno necesita sus vértices."
        )
    if not np.isfinite(shapely.get_coordinates(geometria)).all():
        raise EntradaNoValida(MENSAJE_NO_NUMEROS)
    return geometria


def motivo_no_valida(geometria: BaseGeometry) -> str | None:
    """Explica por qué la geometría no es válida, o devuelve ``None`` si lo es."""
    if shapely.is_valid(geometria):
        return None
    return explicar_motivo_geos(shapely.is_valid_reason(geometria))


def explicar_motivo_geos(motivo_geos: str) -> str:
    """Traduce un motivo de GEOS, p. ej. ``Self-intersection[578150 4456150]``."""
    encontrado = _RE_MOTIVO.match(motivo_geos.strip())
    if not encontrado:
        return f"La geometría no es válida ({motivo_geos})."
    motivo = encontrado["motivo"].strip()
    texto = _MOTIVOS_ES.get(motivo, f"GEOS indica «{motivo}»")
    if encontrado["x"] is not None:
        texto += f" en el punto ({_formatear_numero(encontrado['x'])}, {_formatear_numero(encontrado['y'])})"
    return (
        f"La geometría no es válida: {texto}. No la corregimos automáticamente porque "
        "cualquier reparación cambiaría la superficie sin avisar; revisa el orden de los vértices."
    )


def _explicar_error_wkt(detalle: str) -> str:
    if "closed linestring" in detalle:
        return (
            "La geometría no es válida: un contorno no está cerrado. "
            "El último vértice tiene que repetir el primero."
        )
    if "must have at least" in detalle or "LinearRing" in detalle:
        return "La geometría no es válida: algún contorno tiene menos de 4 vértices."
    return (
        "No entendemos la geometría. Tiene que estar en formato WKT, por ejemplo "
        "«POLYGON ((x1 y1, x2 y2, x3 y3, x1 y1))»."
    )


def _formatear_numero(texto: str) -> str:
    try:
        valor = float(texto)
    except ValueError:
        return texto
    return f"{valor:.3f}".rstrip("0").rstrip(".")
