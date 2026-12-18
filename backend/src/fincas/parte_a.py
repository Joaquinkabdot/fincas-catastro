"""Parte A: calcula las respuestas de la prueba y las guarda en ``resultados.json``.

Uso, desde la raíz del repositorio::

    python -m fincas.parte_a            # consulta el Catastro y guarda sus respuestas
    python -m fincas.parte_a --sin-red  # repite el cálculo con las respuestas guardadas

Además de ``resultados.json`` (con el formato exacto del enunciado) escribe
``datos/parte_a_detalle.json`` con las comprobaciones que se citan en ``RESULTADOS.md``.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import shapely
from pyproj.aoi import AreaOfInterest
from pyproj.transformer import TransformerGroup
from shapely import wkt as shapely_wkt
from shapely.geometry.base import BaseGeometry

from .analisis import (
    CapaCatastro,
    FincaPreparada,
    consultar_catastro,
    preparar_finca,
    superficie_parcela_m2,
)
from .catastro import ClienteCatastro, ParcelaCatastro
from .config import URL_CATASTRO_POR_DEFECTO
from .errores import EntradaNoValida
from .grabacion import TransporteGrabado, TransporteGrabador
from .proyecciones import (
    HUSO_MAX,
    HUSO_MIN,
    a_utm,
    epsg_utm,
    leer_crs,
    nombre_transformacion,
    pasar_a_etrs89,
    superficie_geodesica_m2,
    transformar,
)

FINCA_PINAREJOS = (
    "POLYGON ((577778.48 4455865.50, 578228.48 4455865.50, 578228.48 4456065.50, "
    "578008.48 4456065.50, 578008.48 4456265.50, 577778.48 4456265.50, 577778.48 4455865.50))"
)
CRS_PINAREJOS = "EPSG:23030"
OTRAS_PARCELAS = ("27023A14100219", "38043A01700438")
FINCA_DUDOSA = (
    "POLYGON ((578000 4456000, 578300 4456300, 578300 4456000, 578000 4456300, 578000 4456000))"
)

DECIMALES_HA = 4  # 0,0001 ha = 1 m²
DECIMALES_PCT = 4
DECIMALES_M2 = 1

#: El WFS del Catastro publica las coordenadas en grados con 6 decimales (unos 10 cm).
DECIMALES_CATASTRO = 6
SIMULACIONES_REDONDEO = 300
SEMILLA_REDONDEO = 2026


def calcular(cliente: ClienteCatastro) -> tuple[dict, dict]:
    """Devuelve (resultados con el formato del enunciado, detalle de comprobaciones)."""
    finca = preparar_finca(FINCA_PINAREJOS, CRS_PINAREJOS)
    capa = consultar_catastro(finca, cliente)
    if capa.estado != "ok":
        raise RuntimeError(
            f"El Catastro no devolvió las parcelas de la finca: {capa.motivo} ({capa.detalle})"
        )

    parcelas = [
        {
            "refcat": p.refcat,
            "ha_dentro": round(p.ha_dentro, DECIMALES_HA),
            "pct_finca": round(p.pct_finca, DECIMALES_PCT),
            "pct_parcela": round(p.pct_parcela, DECIMALES_PCT),
        }
        for p in capa.parcelas
    ]

    otras, detalle_otras = {}, {}
    for refcat in OTRAS_PARCELAS:
        respuesta = cliente.consultar_refcat(refcat)
        if respuesta.estado != "ok" or len(respuesta.parcelas) != 1:
            raise RuntimeError(
                f"No se pudo leer la parcela {refcat}: {respuesta.motivo} ({respuesta.detalle})"
            )
        parcela = respuesta.parcelas[0]
        superficie, huso = superficie_parcela_m2(parcela)
        otras[refcat] = {
            "superficie_calculada_m2": round(superficie, DECIMALES_M2),
            "superficie_catastro_m2": parcela.superficie_catastro_m2,
        }
        detalle_otras[refcat] = _detalle_parcela(parcela, superficie, huso)

    try:
        preparar_finca(FINCA_DUDOSA, None)
    except EntradaNoValida as error:
        dudosa = {"aceptada": False, "superficie_ha": None, "motivo": str(error)}
    else:  # pragma: no cover - no debe ocurrir
        raise RuntimeError("La finca dudosa no debería aceptarse")

    resultados = {
        "superficie_ha": round(finca.superficie_ha, DECIMALES_HA),
        "parcelas": parcelas,
        "otras_parcelas": otras,
        "finca_dudosa": dudosa,
    }
    detalle = {
        "finca": _detalle_finca(finca, capa),
        "sin_transformar": _control_sin_transformar(cliente, capa),
        "otras_parcelas": detalle_otras,
        "finca_dudosa": _detalle_dudosa(),
    }
    return resultados, detalle


def _detalle_finca(finca: FincaPreparada, capa: CapaCatastro) -> dict:
    original = shapely_wkt.loads(FINCA_PINAREJOS)
    # Desplazamiento ED50 → ETRS89 de cada vértice, en metros: los dos en UTM huso 30.
    sin_densificar, _ = pasar_a_etrs89(original, leer_crs(CRS_PINAREJOS), densificar_m=None)
    vertices_etrs89 = shapely.get_coordinates(a_utm(sin_densificar, finca.huso))
    desplazamientos = [
        math.dist(a, b)
        for a, b in zip(shapely.get_coordinates(original), vertices_etrs89, strict=True)
    ]
    return {
        "crs_origen": finca.crs_nombre,
        "transformacion": finca.transformacion.como_dict(),
        "comparacion_con_helmert": _comparar_con_helmert(original, finca),
        "desplazamiento_ed50_etrs89_m": {
            "min": round(min(desplazamientos), 2),
            "max": round(max(desplazamientos), 2),
        },
        "huso_utm": finca.huso,
        "crs_superficie": f"EPSG:{epsg_utm(finca.huso)}",
        "superficie_utm_m2": round(finca.superficie_m2, 2),
        "superficie_geodesica_m2": round(finca.superficie_geodesica_m2, 2),
        "diferencia_geodesica_pct": round(
            (finca.superficie_geodesica_m2 - finca.superficie_m2) / finca.superficie_m2 * 100, 4
        ),
        "superficie_plano_ed50_m2": round(original.area, 2),
        "num_parcelas": len(capa.parcelas),
        "suma_pct_finca": round(sum(p.pct_finca for p in capa.parcelas), 6),
        "suma_ha_dentro": round(sum(p.ha_dentro for p in capa.parcelas), 6),
        "suma_ha_dentro_redondeadas": round(
            sum(round(p.ha_dentro, DECIMALES_HA) for p in capa.parcelas), DECIMALES_HA
        ),
        "suma_pct_finca_redondeados": round(
            sum(round(p.pct_finca, DECIMALES_PCT) for p in capa.parcelas), DECIMALES_PCT
        ),
        "parcelas": [
            {
                "refcat": p.refcat,
                "dentro_m2": round(p.superficie_dentro_m2, 2),
                "parcela_calculada_m2": round(p.superficie_parcela_m2, 2),
                "parcela_catastro_m2": p.superficie_catastro_m2,
                **_contraste_con_catastro(
                    p.geometria_parcela,
                    finca.huso,
                    p.superficie_parcela_m2,
                    p.superficie_catastro_m2,
                ),
            }
            for p in capa.parcelas
        ],
    }


def _comparar_con_helmert(original: BaseGeometry, finca: FincaPreparada) -> dict | None:
    """Cuánto cambia cada vértice con la transformación de 7 parámetros en vez de la rejilla."""
    oeste, sur, este, norte = finca.geometria_etrs89.bounds
    grupo = TransformerGroup(
        "EPSG:23030",
        f"EPSG:{epsg_utm(finca.huso)}",
        always_xy=True,
        area_of_interest=AreaOfInterest(oeste, sur, este, norte),
    )
    rejilla = next((t for t in grupo.transformers if "ED50 to ETRS89 (12)" in t.description), None)
    helmert = next((t for t in grupo.transformers if "ED50 to ETRS89 (7)" in t.description), None)
    if rejilla is None or helmert is None:
        return None
    con_rejilla = shapely.get_coordinates(transformar(original, rejilla))
    con_helmert = transformar(original, helmert)
    diferencias = [
        math.dist(a, b)
        for a, b in zip(con_rejilla, shapely.get_coordinates(con_helmert), strict=True)
    ]
    return {
        "helmert": nombre_transformacion(helmert),
        "precision_helmert_m": helmert.accuracy,
        "max_diferencia_m": round(max(diferencias), 3),
        "superficie_con_helmert_m2": round(con_helmert.area, 2),
    }


def _control_sin_transformar(cliente: ClienteCatastro, capa_buena: CapaCatastro) -> dict:
    """Qué saldría tomando las coordenadas ED50 como si ya fueran ETRS89 (el error típico)."""
    finca_mal = preparar_finca(FINCA_PINAREJOS, "EPSG:25830")
    capa_mal = consultar_catastro(finca_mal, cliente)
    buenas = {p.refcat for p in capa_buena.parcelas}
    malas = {p.refcat for p in capa_mal.parcelas}
    return {
        "estado": capa_mal.estado,
        "num_parcelas": len(malas),
        "coinciden": sorted(buenas & malas),
        "solo_sin_transformar": sorted(malas - buenas),
        "pct_finca_sobre_parcelas_correctas": round(
            sum(p.pct_finca for p in capa_mal.parcelas if p.refcat in buenas), 2
        ),
    }


def _detalle_parcela(parcela: ParcelaCatastro, superficie: float, huso: int) -> dict:
    geodesica = superficie_geodesica_m2(parcela.geometria)
    declarada = parcela.superficie_catastro_m2
    return {
        "huso_utm": huso,
        "centroide_lon_lat": [
            round(parcela.geometria.centroid.x, 5),
            round(parcela.geometria.centroid.y, 5),
        ],
        "vertices": int(shapely.get_num_coordinates(parcela.geometria)),
        "huecos": sum(len(p.interiors) for p in shapely.get_parts(parcela.geometria)),
        "superficie_utm_m2": round(superficie, 2),
        "superficie_geodesica_m2": round(geodesica, 2),
        "superficie_catastro_m2": declarada,
        "diferencia_utm_m2": round(superficie - declarada, 2) if declarada else None,
        "diferencia_utm_pct": round((superficie - declarada) / declarada * 100, 4)
        if declarada
        else None,
        "diferencia_geodesica_pct": (
            round((geodesica - declarada) / declarada * 100, 4) if declarada else None
        ),
        **_contraste_con_catastro(parcela.geometria, huso, superficie, declarada),
        "superficie_en_cada_huso_m2": {
            f"EPSG:{epsg_utm(h)}": round(a_utm(parcela.geometria, h).area, 2)
            for h in range(HUSO_MIN, HUSO_MAX + 1)
        },
    }


def _contraste_con_catastro(
    geometria: BaseGeometry, huso: int, calculada: float, declarada: float | None
) -> dict:
    """La diferencia con cp:areaValue, comparada con el ruido que mete el redondeo."""
    ruido = ruido_por_redondeo_m2(geometria, huso)
    return {
        "ruido_redondeo_m2": round(ruido, 2),
        "diferencia_en_sigmas": (
            round((calculada - declarada) / ruido, 1) + 0.0  # + 0.0 evita un «-0.0»
            if declarada and ruido
            else None
        ),
    }


def ruido_por_redondeo_m2(geometria_etrs89: BaseGeometry, huso: int) -> float:
    """Cuánto varía la superficie solo porque el Catastro publica los vértices con 6 decimales.

    Cada coordenada publicada puede estar hasta medio millonésimo de grado (unos 5 cm) lejos
    de la que tiene el Catastro. Se recalcula la superficie moviendo cada vértice al azar dentro
    de ese margen y se devuelve la desviación típica, en m². La semilla es fija, así que el
    resultado es siempre el mismo.
    """
    rng = np.random.default_rng(SEMILLA_REDONDEO)
    margen = 0.5 * 10.0**-DECIMALES_CATASTRO

    def mover(anillo) -> np.ndarray:
        puntos = np.asarray(anillo.coords)[:-1]
        puntos = puntos + rng.uniform(-margen, margen, size=puntos.shape)
        return np.vstack([puntos, puntos[:1]])  # el anillo sigue cerrado

    poligonos = [p for p in shapely.get_parts(geometria_etrs89) if p.geom_type == "Polygon"]
    superficies = [
        a_utm(
            shapely.MultiPolygon(
                [
                    shapely.Polygon(mover(p.exterior), [mover(h) for h in p.interiors])
                    for p in poligonos
                ]
            ),
            huso,
        ).area
        for _ in range(SIMULACIONES_REDONDEO)
    ]
    return float(np.std(superficies))


def _detalle_dudosa() -> dict:
    """Por qué no se repara: cada «arreglo» da una superficie distinta."""
    lazo = shapely_wkt.loads(FINCA_DUDOSA)
    return {
        "es_valida": bool(lazo.is_valid),
        "motivo_geos": shapely.is_valid_reason(lazo),
        "superficie_sin_reparar": round(lazo.area, 2),
        "superficie_make_valid": round(shapely.make_valid(lazo).area, 2),
        "superficie_buffer_0": round(lazo.buffer(0).area, 2),
        # Los 4 vértices son las esquinas de un cuadrado de 300 x 300 con dos intercambiados.
        "superficie_envolvente_convexa": round(lazo.convex_hull.area, 2),
        "nota": "En unidades del plano de las coordenadas (serían m² si fueran UTM): solo "
        "ilustran que cada reparación da una superficie distinta.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calcula la Parte A y escribe resultados.json")
    parser.add_argument("--salida", type=Path, default=Path("resultados.json"))
    parser.add_argument("--datos", type=Path, default=Path("datos"))
    parser.add_argument(
        "--sin-red", action="store_true", help="usar las respuestas guardadas en datos/catastro"
    )
    parser.add_argument("--url", default=URL_CATASTRO_POR_DEFECTO, help="WFS del Catastro")
    args = parser.parse_args(argv)

    directorio = args.datos / "catastro"
    transporte = TransporteGrabado(directorio) if args.sin_red else TransporteGrabador(directorio)
    with ClienteCatastro(args.url, timeout_s=60, transporte=transporte) as cliente:
        try:
            resultados, detalle = calcular(cliente)
        except (RuntimeError, FileNotFoundError) as error:
            print(f"ERROR: {error}", file=sys.stderr)
            return 1
    if isinstance(transporte, TransporteGrabador):
        transporte.guardar_manifiesto()

    args.salida.write_text(
        json.dumps(resultados, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    ruta_detalle = args.datos / "parte_a_detalle.json"
    ruta_detalle.write_text(
        json.dumps(detalle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    _imprimir_resumen(resultados, detalle)
    print(f"Guardado en {args.salida} y {ruta_detalle}")
    return 0


def _imprimir_resumen(resultados: dict, detalle: dict) -> None:
    finca = detalle["finca"]
    transformacion = finca["transformacion"]
    desplazamiento = finca["desplazamiento_ed50_etrs89_m"]
    print(
        f"1) Superficie: {resultados['superficie_ha']} ha en {finca['crs_superficie']}; "
        f"geodésica {finca['superficie_geodesica_m2'] / 10_000:.4f} ha "
        f"({finca['diferencia_geodesica_pct']:+.3f} %)"
    )
    print(
        f"   {transformacion['descripcion']} (±{transformacion['precision_m']} m); "
        f"desplazamiento ED50→ETRS89 {desplazamiento['min']}-{desplazamiento['max']} m"
    )
    print(
        f"2) {finca['num_parcelas']} parcelas; suma pct_finca {finca['suma_pct_finca']:.4f} %; "
        f"suma ha_dentro {finca['suma_ha_dentro']:.4f} ha"
    )
    for refcat, datos in resultados["otras_parcelas"].items():
        otra = detalle["otras_parcelas"][refcat]
        print(
            f"3) {refcat}: calculada {datos['superficie_calculada_m2']} m², Catastro "
            f"{datos['superficie_catastro_m2']} m² ({otra['diferencia_utm_pct']:+.4f} %, "
            f"{otra['diferencia_en_sigmas']:+.1f} σ del redondeo de las coordenadas)"
        )
    sigmas = [p["diferencia_en_sigmas"] for p in finca["parcelas"]] + [
        o["diferencia_en_sigmas"] for o in detalle["otras_parcelas"].values()
    ]
    print(
        f"   En las {len(sigmas)} parcelas, la diferencia con cp:areaValue está dentro de "
        f"±{max(abs(s) for s in sigmas):.1f} σ del redondeo a {DECIMALES_CATASTRO} decimales."
    )
    print(f"4) Finca dudosa aceptada: {resultados['finca_dudosa']['aceptada']}")


if __name__ == "__main__":
    sys.exit(main())
