import { etiquetaEstado, formatoHa } from "../textos";
import type { FincaResumen } from "../tipos";
import { Aviso } from "./Aviso";
import { IconoSiguiente, IconoTono } from "./Iconos";

interface Props {
  fincas: FincaResumen[] | null;
  error: string | null;
  cargando: boolean;
  onReintentar: () => void;
}

export function ListaFincas({ fincas, error, cargando, onReintentar }: Props) {
  return (
    <section className="seccion" aria-labelledby="titulo-lista" aria-busy={cargando}>
      <div className="seccion-cabecera">
        <h2 id="titulo-lista">Fincas guardadas</h2>
        {fincas && fincas.length > 0 && <span className="contador">{fincas.length}</span>}
      </div>
      <Contenido fincas={fincas} error={error} cargando={cargando} onReintentar={onReintentar} />
    </section>
  );
}

function Contenido({ fincas, error, cargando, onReintentar }: Props) {
  if (error) {
    return (
      <Aviso mensaje={{ tono: "error", titulo: "No se ha podido cargar la lista", texto: error }}>
        <button type="button" className="boton boton-secundario boton-chico" onClick={onReintentar}>
          Volver a intentarlo
        </button>
      </Aviso>
    );
  }
  if (!fincas) {
    return <p className="secundario">{cargando ? "Cargando las fincas…" : ""}</p>;
  }
  if (fincas.length === 0) {
    return (
      <p className="vacio">
        Todavía no hay ninguna finca. Da de alta la primera con el formulario o carga un ejemplo.
      </p>
    );
  }
  // Las más recientes primero.
  const ordenadas = [...fincas].sort((a, b) => b.id - a.id);
  return (
    <ul className="lista-fincas">
      {ordenadas.map((finca) => {
        const estado = etiquetaEstado(finca.estado_catastro);
        return (
          <li key={finca.id}>
            <a className="ficha" href={`#/fincas/${finca.id}`}>
              <span className="ficha-nombre">{finca.nombre}</span>
              <span className="ficha-sup">{formatoHa(finca.superficie_ha, 2)}</span>
              <span className="estado">
                <IconoTono tono={estado.tono} tamano={16} />
                {estado.texto}
              </span>
              <span className="ficha-flecha">
                <IconoSiguiente />
              </span>
            </a>
          </li>
        );
      })}
    </ul>
  );
}
