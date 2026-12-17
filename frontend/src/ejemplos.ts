import type { FincaNueva } from "./tipos";

export interface Ejemplo extends FincaNueva {
  /** Qué tiene de particular, para saber qué esperar antes de cargarlo. */
  detalle: string;
}

/** Fincas del enunciado, para probar sin tener que copiar coordenadas. */
export const EJEMPLOS: Ejemplo[] = [
  {
    detalle: "En Cuenca, con coordenadas en ED50",
    nombre: "Los Pinarejos",
    crs: "EPSG:23030",
    geometria:
      "POLYGON ((577778.48 4455865.50, 578228.48 4455865.50, 578228.48 4456065.50, " +
      "578008.48 4456065.50, 578008.48 4456265.50, 577778.48 4456265.50, 577778.48 4455865.50))",
  },
  {
    detalle: "Con dos errores, para ver cómo se avisan",
    nombre: "Finca dudosa",
    crs: null,
    geometria:
      "POLYGON ((578000 4456000, 578300 4456300, 578300 4456000, 578000 4456300, 578000 4456000))",
  },
];
