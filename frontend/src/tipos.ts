// Lo que devuelve la API (ver backend/src/fincas/api/esquemas.py).
import type { Geometry } from "geojson";

export type EstadoCapa = "ok" | "vacio" | "fallida" | "pendiente";

export interface Parcela {
  refcat: string;
  ha_dentro: number;
  pct_finca: number;
  pct_parcela: number;
  superficie_parcela_ha: number;
  superficie_catastro_m2: number | null;
  geometria_catastro_reparada: boolean;
  /** Parte de la parcela que cae dentro de la finca (ETRS89, x = longitud). */
  geometria: Geometry | null;
  /** Parcela entera. */
  geometria_parcela: Geometry | null;
}

export interface Capa {
  capa: "catastro";
  estado: EstadoCapa;
  motivo: string | null;
  detalle: string | null;
  consultada_en: string | null;
  num_parcelas: number;
}

export interface Transformacion {
  descripcion: string;
  precision_m: number | null;
  mejor_posible: boolean;
  no_disponible: string | null;
}

export interface FincaResumen {
  id: number;
  nombre: string;
  superficie_ha: number;
  estado_catastro: EstadoCapa | null;
  creada_en: string | null;
}

export interface Finca {
  id: number;
  nombre: string;
  superficie_ha: number;
  parcelas: Parcela[];
  capas: Capa[];
  crs: string;
  superficie_geodesica_ha: number;
  huso_utm: number;
  crs_calculo: string;
  transformacion: Transformacion;
  suma_pct_finca: number | null;
  geometria: Geometry;
  creada_en: string | null;
  actualizada_en: string | null;
}

export interface FincaNueva {
  nombre: string;
  geometria: string;
  crs: string | null;
}
