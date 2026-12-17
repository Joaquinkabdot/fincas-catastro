// Utilidades GeoJSON para el mapa. La API ya devuelve las geometrías en ETRS89 con
// x = longitud, y = latitud, que es lo que espera MapLibre: aquí no se reproyecta nada.
import type { Feature, FeatureCollection, Geometry, Position } from "geojson";

import type { Parcela } from "./tipos";

/** [[oeste, sur], [este, norte]], el formato de `fitBounds`. */
export type Limites = [[number, number], [number, number]];

export function limites(geometrias: readonly (Geometry | null | undefined)[]): Limites | null {
  let oeste = Infinity;
  let sur = Infinity;
  let este = -Infinity;
  let norte = -Infinity;
  const ampliar = (punto: Position) => {
    const [x, y] = punto;
    if (x === undefined || y === undefined) return;
    oeste = Math.min(oeste, x);
    este = Math.max(este, x);
    sur = Math.min(sur, y);
    norte = Math.max(norte, y);
  };
  for (const geometria of geometrias) if (geometria) recorrer(geometria, ampliar);
  return Number.isFinite(oeste) ? [[oeste, sur], [este, norte]] : null;
}

function recorrer(g: Geometry, visitar: (punto: Position) => void): void {
  switch (g.type) {
    case "Point":
      visitar(g.coordinates);
      break;
    case "MultiPoint":
    case "LineString":
      for (const punto of g.coordinates) visitar(punto);
      break;
    case "MultiLineString":
    case "Polygon":
      for (const anillo of g.coordinates) for (const punto of anillo) visitar(punto);
      break;
    case "MultiPolygon":
      for (const poligono of g.coordinates)
        for (const anillo of poligono) for (const punto of anillo) visitar(punto);
      break;
    case "GeometryCollection":
      for (const parte of g.geometries) recorrer(parte, visitar);
      break;
  }
}

export interface PropiedadesParcela {
  refcat: string;
  ha_dentro: number;
  pct_finca: number;
  pct_parcela: number;
}

/** Parcelas como GeoJSON. El `id` es su posición en la lista, para `feature-state`. */
export function coleccionParcelas(
  parcelas: readonly Parcela[],
  campo: "geometria" | "geometria_parcela",
): FeatureCollection<Geometry, PropiedadesParcela> {
  const features: Feature<Geometry, PropiedadesParcela>[] = [];
  parcelas.forEach((p, i) => {
    const geometry = p[campo];
    if (!geometry) return;
    const { refcat, ha_dentro, pct_finca, pct_parcela } = p;
    features.push({
      type: "Feature",
      id: i,
      geometry,
      properties: { refcat, ha_dentro, pct_finca, pct_parcela },
    });
  });
  return { type: "FeatureCollection", features };
}

export const COLECCION_VACIA: FeatureCollection = { type: "FeatureCollection", features: [] };
