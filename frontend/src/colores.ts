// Color de las parcelas en el mapa: una rampa secuencial de un solo tono (azul), de claro a
// oscuro. Cuanto más oscura, más parte de la finca ocupa la parcela. Son los pasos 200 → 700
// de la paleta de referencia; el paso 100 casi no se distingue sobre el mapa base.
export const RAMPA_AZUL = [
  "#9dc8f7",
  "#84b9f3",
  "#6aabf1",
  "#519ced",
  "#338ced",
  "#257de0",
  "#2370cd",
  "#1b64be",
  "#1757ac",
  "#0f4a96",
  "#0e3d7e",
] as const;

export const AZUL_OSCURO = RAMPA_AZUL[10];

/** Paradas de la expresión `interpolate` de MapLibre: valor, color, valor, color… */
export function paradasRampa(maximo: number): (number | string)[] {
  const ultimo = RAMPA_AZUL.length - 1;
  return RAMPA_AZUL.flatMap((color, i) => [(maximo * i) / ultimo, color]);
}

/** El mismo color que pinta el mapa para un valor (interpolación lineal en RGB). */
export function colorRampa(valor: number, maximo: number): string {
  if (!(maximo > 0)) return AZUL_OSCURO;
  const ultimo = RAMPA_AZUL.length - 1;
  const t = Math.min(Math.max(valor / maximo, 0), 1) * ultimo;
  const i = Math.min(Math.floor(t), ultimo - 1);
  return mezclar(RAMPA_AZUL[i] ?? AZUL_OSCURO, RAMPA_AZUL[i + 1] ?? AZUL_OSCURO, t - i);
}

/** Degradado CSS de la leyenda, con los mismos colores y en el mismo orden. */
export const DEGRADADO_LEYENDA = `linear-gradient(to right, ${RAMPA_AZUL.join(", ")})`;

function mezclar(a: string, b: string, t: number): string {
  const [ra, ga, ba] = rgb(a);
  const [rb, gb, bb] = rgb(b);
  return hex(ra + (rb - ra) * t, ga + (gb - ga) * t, ba + (bb - ba) * t);
}

function rgb(color: string): [number, number, number] {
  const n = Number.parseInt(color.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function hex(...canales: number[]): string {
  return `#${canales.map((c) => Math.round(c).toString(16).padStart(2, "0")).join("")}`;
}
