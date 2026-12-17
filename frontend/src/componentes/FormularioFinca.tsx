import { type FormEvent, useEffect, useId, useRef, useState } from "react";

import { api } from "../api";
import { mensajeDeError } from "../datos";
import { EJEMPLOS, type Ejemplo } from "../ejemplos";
import { SISTEMAS, partirMotivos } from "../textos";
import type { Finca } from "../tipos";
import { IconoTono } from "./Iconos";

const OTRO = "otro";
const GRUPOS = [...new Set(SISTEMAS.map((s) => s.grupo))];

/**
 * Alta de una finca. No se valida nada aquí: la API explica qué falla (sistema que falta,
 * límite que se cruza…) y el formulario lo muestra tal cual, en forma de lista.
 */
export function FormularioFinca({ onCreada }: { onCreada: (finca: Finca) => void }) {
  const [nombre, setNombre] = useState("");
  const [sistema, setSistema] = useState("");
  const [otro, setOtro] = useState("");
  const [wkt, setWkt] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const cajaError = useRef<HTMLDivElement>(null);
  const id = useId();

  useEffect(() => {
    if (error) cajaError.current?.focus();
  }, [error]);

  function cargarEjemplo(ejemplo: Ejemplo) {
    setNombre(ejemplo.nombre);
    setSistema(ejemplo.crs ?? "");
    setOtro("");
    setWkt(ejemplo.geometria);
    setError(null);
  }

  async function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    if (enviando) return;
    setEnviando(true);
    setError(null);
    const crs = (sistema === OTRO ? otro : sistema).trim();
    try {
      const finca = await api.crear({ nombre, geometria: wkt, crs: crs || null });
      setNombre("");
      setSistema("");
      setOtro("");
      setWkt("");
      onCreada(finca);
    } catch (e) {
      setError(mensajeDeError(e));
    } finally {
      setEnviando(false);
    }
  }

  const problemas = error ? partirMotivos(error) : null;

  return (
    <section className="seccion" aria-labelledby="titulo-panel">
      <div className="seccion-intro">
        <h2 id="titulo-panel" tabIndex={-1}>
          Nueva finca
        </h2>
        <p className="entradilla">
          Dibuja el límite de la finca y te decimos qué parcelas del Catastro ocupa y cuánto de
          cada una.
        </p>
      </div>

      <div className="ejemplos">
        <p id={`${id}-ejemplos`}>¿Sin datos a mano? Carga un ejemplo:</p>
        <div className="ejemplos-lista" role="group" aria-labelledby={`${id}-ejemplos`}>
          {EJEMPLOS.map((ejemplo) => (
            <button
              key={ejemplo.nombre}
              type="button"
              className="ejemplo"
              onClick={() => cargarEjemplo(ejemplo)}
            >
              <strong>{ejemplo.nombre}</strong>
              <span>{ejemplo.detalle}</span>
            </button>
          ))}
        </div>
      </div>

      <form className="formulario" onSubmit={enviar} noValidate>
        <div className="campo">
          <label htmlFor={`${id}-nombre`}>Nombre de la finca</label>
          <input
            id={`${id}-nombre`}
            value={nombre}
            onChange={(e) => setNombre(e.target.value)}
            autoComplete="off"
            maxLength={200}
          />
        </div>

        <div className="campo">
          <label htmlFor={`${id}-crs`}>Sistema de coordenadas</label>
          <select
            id={`${id}-crs`}
            value={sistema}
            onChange={(e) => setSistema(e.target.value)}
            aria-describedby={`${id}-crs-ayuda`}
          >
            <option value="">Elige uno…</option>
            {GRUPOS.map((grupo) => (
              <optgroup key={grupo} label={grupo}>
                {SISTEMAS.filter((s) => s.grupo === grupo).map((s) => (
                  <option key={s.codigo} value={s.codigo}>
                    {s.nombre} · {s.codigo}
                  </option>
                ))}
              </optgroup>
            ))}
            <option value={OTRO}>Otro (escribir el código EPSG)</option>
          </select>
          <p id={`${id}-crs-ayuda`} className="ayuda">
            Viene en el plano o en el archivo de origen, por ejemplo «ETRS89 UTM 30» o «ED50».
          </p>
          {sistema === OTRO && (
            <input
              aria-label="Código EPSG del sistema de coordenadas"
              placeholder="Por ejemplo, EPSG:25830"
              value={otro}
              onChange={(e) => setOtro(e.target.value)}
              autoComplete="off"
            />
          )}
        </div>

        <div className="campo">
          <label htmlFor={`${id}-wkt`}>Límite de la finca</label>
          <textarea
            id={`${id}-wkt`}
            value={wkt}
            onChange={(e) => setWkt(e.target.value)}
            spellCheck={false}
            rows={5}
            placeholder="POLYGON ((x y, x y, x y, x y))"
            aria-describedby={`${id}-wkt-ayuda`}
          />
          <p id={`${id}-wkt-ayuda`} className="ayuda">
            Las coordenadas del contorno en formato WKT (POLYGON o MULTIPOLYGON), en el sistema
            elegido arriba.
          </p>
        </div>

        {problemas && (
          <div ref={cajaError} className="aviso aviso-error" role="alert" tabIndex={-1}>
            <IconoTono tono="error" />
            <div className="aviso-cuerpo">
              <p className="aviso-titulo">No se ha podido guardar la finca</p>
              {problemas.intro ? (
                <>
                  <p className="aviso-texto">{problemas.intro}</p>
                  <ol>
                    {problemas.motivos.map((motivo) => (
                      <li key={motivo}>{motivo}</li>
                    ))}
                  </ol>
                </>
              ) : (
                <p className="aviso-texto">{problemas.motivos[0]}</p>
              )}
            </div>
          </div>
        )}

        <button
          type="submit"
          className="boton boton-principal"
          disabled={enviando}
          aria-busy={enviando}
        >
          {enviando ? "Guardando…" : "Guardar y cruzar con el Catastro"}
        </button>
      </form>
    </section>
  );
}
