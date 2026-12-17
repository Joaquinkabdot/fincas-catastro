import type { Finca, FincaNueva, FincaResumen } from "./tipos";

/** En desarrollo y con Docker la API está en el mismo origen; si no, VITE_API_URL. */
const BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");

export class ErrorApi extends Error {
  readonly estado: number;

  constructor(mensaje: string, estado: number) {
    super(mensaje);
    this.name = "ErrorApi";
    this.estado = estado;
  }
}

async function pedir<T>(ruta: string, opciones: RequestInit = {}): Promise<T> {
  let respuesta: Response;
  try {
    respuesta = await fetch(`${BASE}${ruta}`, {
      ...opciones,
      headers: { Accept: "application/json", "Content-Type": "application/json" },
    });
  } catch {
    throw new ErrorApi(
      "No hay conexión con el servidor. Comprueba tu conexión o que la aplicación esté en marcha, y vuelve a intentarlo.",
      0,
    );
  }
  if (!respuesta.ok) {
    throw new ErrorApi(await leerError(respuesta), respuesta.status);
  }
  return (await respuesta.json()) as T;
}

async function leerError(respuesta: Response): Promise<string> {
  try {
    const cuerpo: unknown = await respuesta.json();
    if (cuerpo && typeof cuerpo === "object" && "detail" in cuerpo) {
      const detalle = (cuerpo as { detail: unknown }).detail;
      if (typeof detalle === "string" && detalle) return detalle;
    }
  } catch {
    // La respuesta no es JSON: se explica con el código HTTP.
  }
  if (respuesta.status === 404) return "No encontramos esa finca. Puede que ya no exista.";
  if (respuesta.status >= 500) {
    return "El servidor ha tenido un problema. Vuelve a intentarlo en unos minutos.";
  }
  return `El servidor ha rechazado la petición (código ${respuesta.status}).`;
}

export const api = {
  listar: () => pedir<FincaResumen[]>("/fincas"),
  obtener: (id: number) => pedir<Finca>(`/fincas/${id}`),
  /** Responde enseguida con el Catastro «pendiente»; el cruce sigue en segundo plano. */
  crear: (finca: FincaNueva) =>
    pedir<Finca>("/fincas?asincrono=true", { method: "POST", body: JSON.stringify(finca) }),
  reanalizar: (id: number) =>
    pedir<Finca>(`/fincas/${id}/analisis?asincrono=true`, { method: "POST" }),
};
