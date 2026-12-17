// Estado de la aplicación: ruta (en el «hash» de la URL), lista de fincas y finca abierta.
import { useCallback, useEffect, useRef, useState } from "react";

import { ErrorApi, api } from "./api";
import { estadoCatastro } from "./textos";
import type { Finca, FincaResumen } from "./tipos";

/** Cada cuánto se vuelve a preguntar mientras el Catastro está «pendiente». */
const ESPERA_SONDEO_MS = 1500;

export type Ruta = { vista: "inicio" } | { vista: "finca"; id: number };

function leerRuta(): Ruta {
  const coincidencia = /^#\/fincas\/(\d+)\/?$/.exec(window.location.hash);
  return coincidencia ? { vista: "finca", id: Number(coincidencia[1]) } : { vista: "inicio" };
}

export function useRuta(): Ruta {
  const [ruta, setRuta] = useState(leerRuta);
  useEffect(() => {
    const alCambiar = () => setRuta(leerRuta());
    window.addEventListener("hashchange", alCambiar);
    return () => window.removeEventListener("hashchange", alCambiar);
  }, []);
  return ruta;
}

export function irA(hash: string): void {
  if (window.location.hash !== hash) window.location.hash = hash;
}

export function mensajeDeError(error: unknown): string {
  return error instanceof ErrorApi
    ? error.message
    : "Ha ocurrido un error inesperado. Vuelve a intentarlo.";
}

export function useListaFincas() {
  const [fincas, setFincas] = useState<FincaResumen[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);

  const recargar = useCallback(async () => {
    setCargando(true);
    try {
      setFincas(await api.listar());
      setError(null);
    } catch (e) {
      setError(mensajeDeError(e));
    } finally {
      setCargando(false);
    }
  }, []);

  return { fincas, error, cargando, recargar };
}

export interface ErrorCarga {
  mensaje: string;
  /** Código HTTP (0 si no hubo respuesta). */
  estado: number;
}

/**
 * Finca abierta. Mientras el cruce con el Catastro está «pendiente» se vuelve a pedir cada
 * 1,5 s; al terminar se avisa (para refrescar la lista).
 */
export function useFinca(id: number | null, alTerminarAnalisis: () => void) {
  const [finca, setFinca] = useState<Finca | null>(null);
  const [error, setError] = useState<ErrorCarga | null>(null);
  const [intento, setIntento] = useState(0);
  const [ronda, setRonda] = useState(0);
  const [reanalizando, setReanalizando] = useState(false);
  const [errorAccion, setErrorAccion] = useState<string | null>(null);

  const avisar = useRef(alTerminarAnalisis);
  useEffect(() => {
    avisar.current = alTerminarAnalisis;
  });

  useEffect(() => {
    setError(null);
    setErrorAccion(null);
    // Si la finca ya está (acaba de crearse), se muestra mientras llega la versión del servidor.
    setFinca((actual) => (actual && actual.id === id ? actual : null));
    if (id === null) return;
    let vigente = true;
    api.obtener(id).then(
      (datos) => {
        if (vigente) setFinca(datos);
      },
      (e: unknown) => {
        if (!vigente) return;
        setError({ mensaje: mensajeDeError(e), estado: e instanceof ErrorApi ? e.estado : 0 });
      },
    );
    return () => {
      vigente = false;
    };
  }, [id, intento]);

  const actual = finca && finca.id === id ? finca : null;
  const pendiente = actual !== null && estadoCatastro(actual) === "pendiente";

  useEffect(() => {
    if (!pendiente || id === null) return;
    let vigente = true;
    const temporizador = window.setTimeout(() => {
      api.obtener(id).then(
        (datos) => {
          if (!vigente) return;
          setFinca(datos);
          if (estadoCatastro(datos) === "pendiente") setRonda((n) => n + 1);
          else avisar.current();
        },
        // Un fallo pasajero no corta el seguimiento: se vuelve a probar en la siguiente ronda.
        () => {
          if (vigente) setRonda((n) => n + 1);
        },
      );
    }, ESPERA_SONDEO_MS);
    return () => {
      vigente = false;
      window.clearTimeout(temporizador);
    };
  }, [id, pendiente, ronda]);

  const reanalizar = useCallback(async () => {
    if (id === null) return;
    setReanalizando(true);
    setErrorAccion(null);
    try {
      setFinca(await api.reanalizar(id));
    } catch (e) {
      setErrorAccion(mensajeDeError(e));
    } finally {
      setReanalizando(false);
    }
  }, [id]);

  const reintentar = useCallback(() => setIntento((n) => n + 1), []);

  return {
    finca: actual,
    error,
    reintentar,
    reanalizar,
    reanalizando,
    errorAccion,
    /** Muestra una finca recién creada sin esperar a pedirla. */
    sembrar: setFinca,
  };
}
