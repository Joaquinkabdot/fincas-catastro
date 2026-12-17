"""Esquemas de entrada y salida de la API (el contrato de la prueba y campos añadidos)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

EstadoCapa = Literal["ok", "vacio", "fallida", "pendiente"]


class FincaEntrada(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "nombre": "Los Pinarejos",
                    "geometria": "POLYGON ((577778.48 4455865.50, 578228.48 4455865.50, "
                    "578228.48 4456065.50, 578008.48 4456065.50, 578008.48 4456265.50, "
                    "577778.48 4456265.50, 577778.48 4455865.50))",
                    "crs": "EPSG:23030",
                }
            ]
        }
    )

    nombre: str = Field(max_length=200, description="Nombre de la finca")
    geometria: str = Field(description="Límite de la finca en WKT (POLYGON o MULTIPOLYGON)")
    crs: str | int | None = Field(
        default=None,
        description="Sistema de coordenadas de la geometría, p. ej. «EPSG:23030». Obligatorio.",
    )


class ParcelaSalida(BaseModel):
    refcat: str
    ha_dentro: float
    pct_finca: float
    pct_parcela: float
    superficie_parcela_ha: float = Field(description="Parcela entera, calculada con su geometría")
    superficie_catastro_m2: float | None = Field(
        description="La que declara el Catastro (cp:areaValue)"
    )
    geometria_catastro_reparada: bool = False
    geometria: dict | None = Field(
        None, description="Parte de la parcela dentro de la finca (GeoJSON)"
    )
    geometria_parcela: dict | None = Field(None, description="Parcela entera (GeoJSON)")


class CapaSalida(BaseModel):
    capa: Literal["catastro"]
    estado: EstadoCapa
    motivo: str | None
    detalle: str | None = Field(None, description="Detalle técnico del fallo, si lo hay")
    consultada_en: datetime | None = None
    num_parcelas: int = 0


class TransformacionSalida(BaseModel):
    descripcion: str
    precision_m: float | None
    mejor_posible: bool
    no_disponible: str | None = None


class FincaResumen(BaseModel):
    id: int
    nombre: str
    superficie_ha: float
    estado_catastro: EstadoCapa | None = None
    creada_en: datetime | None = None


class FincaSalida(BaseModel):
    id: int
    nombre: str
    superficie_ha: float
    parcelas: list[ParcelaSalida]
    capas: list[CapaSalida]
    crs: str
    superficie_geodesica_ha: float
    huso_utm: int
    crs_calculo: str = Field(description="Proyección en la que se mide la superficie")
    transformacion: TransformacionSalida
    suma_pct_finca: float | None = Field(
        description="Suma de pct_finca (≈100 si el Catastro cubre la finca)"
    )
    geometria: dict = Field(description="Finca en ETRS89 (EPSG:4258), GeoJSON con x = longitud")
    creada_en: datetime | None = None
    actualizada_en: datetime | None = None


class Error(BaseModel):
    detail: str
