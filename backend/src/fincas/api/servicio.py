"""Casos de uso de la API: dar de alta una finca, analizarla con el Catastro y presentarla."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..analisis import CapaCatastro, FincaPreparada, a_geojson, consultar_catastro, preparar_finca
from ..catastro import ClienteCatastro
from ..proyecciones import epsg_utm
from .bd import FincaBD
from .esquemas import FincaResumen, FincaSalida

log = logging.getLogger(__name__)

DECIMALES_HA = 4
DECIMALES_PCT = 4

MOTIVO_PENDIENTE = "Consultando el Catastro..."
MOTIVO_INTERRUMPIDO = (
    "El análisis se interrumpió porque el servidor se reinició. Vuelve a lanzarlo."
)
MOTIVO_ERROR_INTERNO = "Ha fallado el análisis por un error interno."


def registrar_finca(
    sesion: Session, nombre: str, wkt: str, crs: str | None, *, consultar_ahora: bool = True
) -> FincaBD:
    """Valida, calcula la superficie, guarda la finca y (si se pide) consulta el Catastro.

    Lanza ``EntradaNoValida`` antes de guardar nada si la finca no se puede aceptar.
    """
    finca = preparar_finca(wkt, crs)
    registro = FincaBD(
        nombre=nombre,
        crs=finca.crs_nombre,
        crs_entrada=(crs or "").strip(),
        geometria_wkt=wkt.strip(),
        geometria=a_geojson(finca.geometria_etrs89),
        superficie_ha=round(finca.superficie_ha, DECIMALES_HA),
        superficie_geodesica_ha=round(finca.superficie_geodesica_m2 / 10_000, DECIMALES_HA),
        huso_utm=finca.huso,
        transformacion=finca.transformacion.como_dict(),
        parcelas=[],
        capas=[_capa_pendiente()],
    )
    if consultar_ahora:
        _consultar_y_aplicar(registro, finca)
    sesion.add(registro)
    sesion.commit()
    return registro


def analizar(sesion: Session, registro: FincaBD) -> FincaBD:
    """(Re)consulta el Catastro para una finca ya guardada y guarda el resultado."""
    finca = preparar_finca(registro.geometria_wkt, registro.crs_entrada)
    _consultar_y_aplicar(registro, finca)
    sesion.commit()
    return registro


def marcar_pendiente(sesion: Session, registro: FincaBD) -> None:
    """Estado intermedio del modo asíncrono: se borra el análisis anterior y se marca «pendiente»."""
    registro.parcelas = []
    registro.capas = [_capa_pendiente()]
    sesion.commit()


def analizar_en_segundo_plano(fabrica, finca_id: int) -> None:
    """En los hilos de análisis de la API: abre su propia sesión (la de la petición se cierra)."""
    with fabrica() as sesion:
        registro = sesion.get(FincaBD, finca_id)
        if registro is None:
            return
        try:
            analizar(sesion, registro)
        except Exception:  # no puede quedarse «pendiente» para siempre
            log.exception("Fallo inesperado analizando la finca %s", finca_id)
            registro.capas = [_capa("fallida", MOTIVO_ERROR_INTERNO, None, 0)]
            sesion.commit()


def marcar_interrumpidas(fabrica) -> int:
    """Al arrancar, las fincas que se quedaron «pendiente» pasan a «fallida»."""
    with fabrica() as sesion:
        marcadas = 0
        for registro in sesion.scalars(select(FincaBD)):
            if any(c.get("estado") == "pendiente" for c in registro.capas or []):
                registro.capas = [_capa("fallida", MOTIVO_INTERRUMPIDO, None, 0)]
                marcadas += 1
        sesion.commit()
        return marcadas


def _consultar_y_aplicar(registro: FincaBD, finca: FincaPreparada) -> None:
    """Consulta el Catastro y deja el resultado en el registro.

    No lanza nunca: si algo falla por un error inesperado (p. ej. una respuesta del Catastro
    que no se había previsto), la capa queda «fallida» y la finca se guarda igualmente.
    """
    try:
        with ClienteCatastro.desde_ajustes() as cliente:
            capa = consultar_catastro(finca, cliente)
        _aplicar_capa(registro, capa)
    except Exception as error:
        log.exception("Fallo inesperado al cruzar la finca con el Catastro")
        capa = CapaCatastro("fallida", MOTIVO_ERROR_INTERNO, f"{type(error).__name__}: {error}")
        _aplicar_capa(registro, capa)
    if capa.estado == "fallida":
        log.warning("Catastro fallido: %s | %s", capa.motivo, capa.detalle)


def _aplicar_capa(registro: FincaBD, capa: CapaCatastro) -> None:
    registro.parcelas = [
        {
            "refcat": p.refcat,
            "ha_dentro": round(p.ha_dentro, DECIMALES_HA),
            "pct_finca": round(p.pct_finca, DECIMALES_PCT),
            "pct_parcela": round(p.pct_parcela, DECIMALES_PCT),
            "superficie_parcela_ha": round(p.superficie_parcela_m2 / 10_000, DECIMALES_HA),
            "superficie_catastro_m2": p.superficie_catastro_m2,
            "geometria_catastro_reparada": p.geometria_catastro_reparada,
            "geometria": a_geojson(p.geometria_dentro),
            "geometria_parcela": a_geojson(p.geometria_parcela),
        }
        for p in capa.parcelas
    ]
    suma = capa.suma_pct_finca
    registro.capas = [
        _capa(
            capa.estado,
            capa.motivo,
            capa.detalle,
            len(capa.parcelas),
            consultada_en=capa.consultada_en,
            suma_pct_finca=None if suma is None else round(suma, DECIMALES_PCT),
        )
    ]


def _capa(
    estado: str,
    motivo: str | None,
    detalle: str | None,
    num_parcelas: int,
    *,
    consultada_en: datetime | None = None,
    suma_pct_finca: float | None = None,
) -> dict:
    return {
        "capa": "catastro",
        "estado": estado,
        "motivo": motivo,
        "detalle": detalle,
        "consultada_en": (consultada_en or datetime.now(UTC)).isoformat(),
        "num_parcelas": num_parcelas,
        "suma_pct_finca": suma_pct_finca,
    }


def _capa_pendiente() -> dict:
    return _capa("pendiente", MOTIVO_PENDIENTE, None, 0)


def a_salida(registro: FincaBD) -> FincaSalida:
    capas = registro.capas or []
    catastro = next((c for c in capas if c.get("capa") == "catastro"), None)
    return FincaSalida(
        id=registro.id,
        nombre=registro.nombre,
        superficie_ha=registro.superficie_ha,
        parcelas=registro.parcelas or [],
        capas=capas,
        crs=registro.crs,
        superficie_geodesica_ha=registro.superficie_geodesica_ha,
        huso_utm=registro.huso_utm,
        crs_calculo=f"EPSG:{epsg_utm(registro.huso_utm)}",
        transformacion=registro.transformacion,
        suma_pct_finca=catastro.get("suma_pct_finca") if catastro else None,
        geometria=registro.geometria,
        creada_en=registro.creada_en,
        actualizada_en=registro.actualizada_en,
    )


def listar(sesion: Session) -> list[FincaResumen]:
    filas = sesion.execute(
        select(
            FincaBD.id, FincaBD.nombre, FincaBD.superficie_ha, FincaBD.capas, FincaBD.creada_en
        ).order_by(FincaBD.id)
    )
    resumen = []
    for fila in filas:
        catastro = next((c for c in fila.capas or [] if c.get("capa") == "catastro"), {})
        resumen.append(
            FincaResumen(
                id=fila.id,
                nombre=fila.nombre,
                superficie_ha=fila.superficie_ha,
                estado_catastro=catastro.get("estado"),
                creada_en=fila.creada_en,
            )
        )
    return resumen
