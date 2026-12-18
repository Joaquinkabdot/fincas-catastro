// Formato de cifras y mensajes en lenguaje claro. Funciones puras: se prueban en textos.test.ts.
import type { Capa, EstadoCapa, Finca, Transformacion } from "./tipos";

const formatos = new Map<number, Intl.NumberFormat>();

function numero(valor: number, decimales: number): string {
  let formato = formatos.get(decimales);
  if (!formato) {
    formato = new Intl.NumberFormat("es-ES", {
      minimumFractionDigits: decimales,
      maximumFractionDigits: decimales,
    });
    formatos.set(decimales, formato);
  }
  return formato.format(valor);
}

export const formatoHa = (ha: number, decimales = 4) => `${numero(ha, decimales)} ha`;
export const formatoPct = (pct: number, decimales = 2) => `${numero(pct, decimales)} %`;
export const formatoM2 = (m2: number) => `${numero(m2, 0)} m²`;
export const formatoNumero = numero;

/** Clase de tamaño para una cifra destacada: en el móvil, «194,4105 ha» ya no cabe a tamaño
 *  grande en su recuadro (136 px). Si aun así no cabe la unidad, baja ella a la línea siguiente,
 *  nunca un trozo de la cifra. */
export function tamanoCifra(
  texto: string,
): "cifra-media" | "cifra-larga" | "cifra-enorme" | undefined {
  if (texto.length <= 7) return undefined; // hasta 99,9999 ha
  if (texto.length <= 9) return "cifra-media"; // hasta 9999,9999 ha
  return texto.length <= 12 ? "cifra-larga" : "cifra-enorme"; // hasta 999.999,9999 ha; más
}

export function formatoFecha(iso: string | null): string {
  if (!iso) return "—";
  const fecha = new Date(iso);
  if (Number.isNaN(fecha.getTime())) return "—";
  return new Intl.DateTimeFormat("es-ES", { dateStyle: "medium", timeStyle: "short" }).format(
    fecha,
  );
}

// ---------------------------------------------------------------------------
// Sistemas de coordenadas que se ofrecen en el formulario
// ---------------------------------------------------------------------------

export interface Sistema {
  codigo: string;
  nombre: string;
  grupo: string;
}

export const SISTEMAS: Sistema[] = [
  { grupo: "ETRS89 (el oficial)", codigo: "EPSG:25829", nombre: "ETRS89 / UTM huso 29 (oeste peninsular)" },
  { grupo: "ETRS89 (el oficial)", codigo: "EPSG:25830", nombre: "ETRS89 / UTM huso 30 (centro peninsular)" },
  { grupo: "ETRS89 (el oficial)", codigo: "EPSG:25831", nombre: "ETRS89 / UTM huso 31 (este peninsular y Baleares)" },
  { grupo: "ETRS89 (el oficial)", codigo: "EPSG:4258", nombre: "ETRS89 en grados (longitud, latitud)" },
  { grupo: "Canarias", codigo: "EPSG:4083", nombre: "REGCAN95 / UTM huso 28" },
  { grupo: "Canarias", codigo: "EPSG:25828", nombre: "ETRS89 / UTM huso 28" },
  { grupo: "ED50 (cartografía antigua)", codigo: "EPSG:23029", nombre: "ED50 / UTM huso 29" },
  { grupo: "ED50 (cartografía antigua)", codigo: "EPSG:23030", nombre: "ED50 / UTM huso 30" },
  { grupo: "ED50 (cartografía antigua)", codigo: "EPSG:23031", nombre: "ED50 / UTM huso 31" },
  { grupo: "Otros", codigo: "EPSG:4326", nombre: "WGS 84 en grados (GPS)" },
  { grupo: "Otros", codigo: "EPSG:3857", nombre: "Web Mercator (mapas web)" },
];

export function nombreSistema(codigo: string): string {
  const sistema = SISTEMAS.find((s) => s.codigo.toUpperCase() === codigo.toUpperCase());
  return sistema ? `${sistema.nombre} (${sistema.codigo})` : codigo;
}

// ---------------------------------------------------------------------------
// Mensajes
// ---------------------------------------------------------------------------

export type Tono = "bien" | "aviso" | "error" | "pendiente";

export interface Mensaje {
  tono: Tono;
  titulo: string;
  texto: string | null;
}

export const PISTA_FORAL =
  "Si la finca está en Navarra o en el País Vasco: allí el catastro es foral y no está en este servicio.";

export function capaCatastro(finca: Pick<Finca, "capas">): Capa | null {
  return finca.capas.find((c) => c.capa === "catastro") ?? null;
}

export function estadoCatastro(finca: Pick<Finca, "capas">): EstadoCapa | null {
  return capaCatastro(finca)?.estado ?? null;
}

/** Etiqueta corta del estado, para la lista de fincas. */
export function etiquetaEstado(estado: EstadoCapa | null): { tono: Tono; texto: string } {
  switch (estado) {
    case "ok":
      return { tono: "bien", texto: "Cruzada con el Catastro" };
    case "vacio":
      return { tono: "aviso", texto: "Sin parcelas del Catastro" };
    case "fallida":
      return { tono: "error", texto: "No se pudo consultar el Catastro" };
    case "pendiente":
      return { tono: "pendiente", texto: "Consultando el Catastro…" };
    case null:
      return { tono: "aviso", texto: "Sin consultar el Catastro" };
  }
}

/** Estado del cruce con el Catastro, explicado para quien no es técnico. */
export function mensajeCatastro(finca: Pick<Finca, "capas" | "suma_pct_finca">): Mensaje {
  const capa = capaCatastro(finca);
  if (!capa) {
    return { tono: "aviso", titulo: "Todavía no se ha consultado el Catastro", texto: null };
  }
  switch (capa.estado) {
    case "pendiente":
      return {
        tono: "pendiente",
        titulo: "Consultando el Catastro…",
        texto: "Suele tardar unos segundos; en fincas muy grandes, algo más.",
      };
    case "ok": {
      const n = capa.num_parcelas;
      const titulo = `Ocupa ${n} ${n === 1 ? "parcela" : "parcelas"} del Catastro`;
      const suma = finca.suma_pct_finca;
      if (suma !== null && suma < 99.5) {
        return {
          tono: "aviso",
          titulo,
          texto: `Las parcelas solo cubren el ${formatoPct(suma, 1)} de la finca. El resto no tiene parcela en el Catastro (por ejemplo, mar o terreno sin catastrar).`,
        };
      }
      if (suma !== null && suma > 100.5) {
        return {
          tono: "aviso",
          titulo,
          texto: `Las parcelas suman el ${formatoPct(suma, 1)} de la finca: en el Catastro hay parcelas que se solapan.`,
        };
      }
      return { tono: "bien", titulo, texto: null };
    }
    case "vacio":
      return {
        tono: "aviso",
        titulo: "El Catastro no tiene parcelas dentro de la finca",
        texto: [capa.motivo, PISTA_FORAL].filter(Boolean).join(" "),
      };
    case "fallida":
      return {
        tono: "error",
        titulo: "No se ha podido consultar el Catastro",
        texto: `${capa.motivo ?? "Error desconocido."} La finca está guardada: puedes volver a intentarlo.`,
      };
  }
}

/**
 * El backend junta varios problemas así: «La finca tiene 2 problemas: 1) … 2) …».
 * Se separan para mostrarlos como lista. Cualquier otro texto se devuelve tal cual.
 */
export function partirMotivos(texto: string): { intro: string | null; motivos: string[] } {
  const cabecera = /^La finca tiene (\d+) problemas:\s*1\)\s*/.exec(texto);
  if (!cabecera) return { intro: null, motivos: [texto] };
  const total = Number(cabecera[1]);
  const motivos: string[] = [];
  let resto = texto.slice(cabecera[0].length);
  for (let i = 2; i <= total; i++) {
    // Se busca el número siguiente en orden, para no partir por «(huso 30) …».
    const siguiente = new RegExp(`\\s${i}\\)\\s`).exec(resto);
    if (!siguiente) break;
    motivos.push(resto.slice(0, siguiente.index).trim());
    resto = resto.slice(siguiente.index + siguiente[0].length);
  }
  motivos.push(resto.trim());
  return { intro: `La finca tiene ${total} problemas:`, motivos };
}

/** Cómo se pasó la finca a ETRS89, en una frase. */
export function describirTransformacion(t: Transformacion): string {
  if (t.precision_m === 0) {
    return "No ha hecho falta cambiar de sistema de referencia: la conversión es exacta.";
  }
  const rejilla = t.descripcion.includes("ED50 to ETRS89 (12)")
    ? " con la rejilla oficial del IGN"
    : "";
  if (t.precision_m === null) return `Convertida a ETRS89${rejilla}.`;
  return `Convertida a ETRS89${rejilla}, con una exactitud de ±${formatoNumero(t.precision_m, t.precision_m < 1 ? 1 : 0)} m.`;
}

/** Aviso si la conversión es tan poco exacta que el cruce puede fallar en los linderos. */
export function avisoPrecision(t: Transformacion): string | null {
  if (t.precision_m === null || t.precision_m <= 2) return null;
  return `La conversión desde este sistema tiene una exactitud de unos ${formatoNumero(t.precision_m, 0)} m: el cruce con el Catastro puede no ser fiable cerca de los linderos.`;
}

/** Ficha de la parcela en la Sede Electrónica del Catastro. */
export function enlaceSedeCatastro(refcat: string): string {
  const rc1 = encodeURIComponent(refcat.slice(0, 7));
  const rc2 = encodeURIComponent(refcat.slice(7, 14));
  return `https://www1.sedecatastro.gob.es/CYCBienInmueble/OVCListaBienes.aspx?rc1=${rc1}&rc2=${rc2}`;
}
