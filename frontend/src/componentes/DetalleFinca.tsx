import type { ErrorCarga } from "../datos";
import {
  avisoPrecision,
  capaCatastro,
  describirTransformacion,
  etiquetaEstado,
  formatoFecha,
  formatoHa,
  formatoNumero,
  formatoPct,
  mensajeCatastro,
  nombreSistema,
  tamanoCifra,
} from "../textos";
import type { Finca } from "../tipos";
import { Aviso } from "./Aviso";
import { IconoVolver } from "./Iconos";
import { TablaParcelas } from "./TablaParcelas";

interface Props {
  finca: Finca | null;
  error: ErrorCarga | null;
  onReintentar: () => void;
  onReanalizar: () => void;
  reanalizando: boolean;
  errorAccion: string | null;
  resaltada: string | null;
  onResaltar: (refcat: string | null) => void;
  onEnfocar: (refcat: string) => void;
}

function Volver() {
  return (
    <a className="volver" href="#/">
      <IconoVolver />
      Todas las fincas
    </a>
  );
}

export function DetalleFinca(props: Props) {
  const { finca, error, onReintentar } = props;

  if (!finca) {
    return (
      <section className="seccion" aria-labelledby="titulo-panel">
        <Volver />
        {error ? (
          <>
            <h2 id="titulo-panel" tabIndex={-1}>
              {error.estado === 404 ? "Esta finca no existe" : "No se ha podido abrir la finca"}
            </h2>
            <Aviso mensaje={{ tono: "error", titulo: error.mensaje, texto: null }}>
              {error.estado !== 404 && (
                <button
                  type="button"
                  className="boton boton-secundario boton-chico"
                  onClick={onReintentar}
                >
                  Volver a intentarlo
                </button>
              )}
            </Aviso>
          </>
        ) : (
          <h2 id="titulo-panel" tabIndex={-1} className="cargando">
            Cargando la finca…
          </h2>
        )}
      </section>
    );
  }

  return <Ficha {...props} finca={finca} />;
}

function Ficha({
  finca,
  onReanalizar,
  reanalizando,
  errorAccion,
  resaltada,
  onResaltar,
  onEnfocar,
}: Props & { finca: Finca }) {
  const capa = capaCatastro(finca);
  const t = finca.transformacion;
  const precision = avisoPrecision(t);
  const diferencia =
    ((finca.superficie_geodesica_ha - finca.superficie_ha) / finca.superficie_ha) * 100;
  const numParcelas =
    capa?.estado === "ok" ? String(capa.num_parcelas) : capa?.estado === "vacio" ? "0" : "—";
  const superficie = formatoNumero(finca.superficie_ha, 4);

  return (
    <article className="seccion detalle" aria-labelledby="titulo-panel">
      <Volver />
      <div className="seccion-intro">
        <h2 id="titulo-panel" tabIndex={-1} className="titulo-finca">
          {finca.nombre}
        </h2>
        <p className="secundario">Guardada el {formatoFecha(finca.creada_en)}</p>
      </div>

      <dl className="cifras">
        <div className="cifra">
          <dt>Superficie</dt>
          <dd className={tamanoCifra(superficie)}>
            {superficie} <span className="unidad">ha</span>
          </dd>
        </div>
        <div className="cifra">
          <dt>Parcelas del Catastro</dt>
          <dd>{numParcelas}</dd>
        </div>
      </dl>

      <div role="status" className="estado-catastro">
        <Aviso mensaje={mensajeCatastro(finca)}>
          {capa?.estado === "fallida" && (
            <button
              type="button"
              className="boton boton-secundario boton-chico"
              onClick={onReanalizar}
              disabled={reanalizando}
            >
              {reanalizando ? "Consultando…" : "Volver a consultar el Catastro"}
            </button>
          )}
        </Aviso>
      </div>
      {errorAccion && (
        <Aviso
          mensaje={{ tono: "error", titulo: "No se ha podido repetir la consulta", texto: errorAccion }}
        />
      )}
      {precision && (
        <Aviso mensaje={{ tono: "aviso", titulo: "Ojo con la exactitud", texto: precision }} />
      )}

      {finca.parcelas.length > 0 && (
        <TablaParcelas
          finca={finca}
          resaltada={resaltada}
          onResaltar={onResaltar}
          onEnfocar={onEnfocar}
        />
      )}

      <details className="tecnico">
        <summary>Detalles técnicos</summary>
        <dl>
          <dt>Sistema de entrada</dt>
          <dd>{nombreSistema(finca.crs)}</dd>
          <dt>Paso a ETRS89</dt>
          <dd>
            {describirTransformacion(t)}
            <code className="codigo">{t.descripcion}</code>
          </dd>
          {t.no_disponible && (
            <>
              <dt>Más precisa, no instalada</dt>
              <dd>
                <code className="codigo">{t.no_disponible}</code>
              </dd>
            </>
          )}
          <dt>Superficie</dt>
          <dd>
            Medida en el plano de su huso UTM ({finca.crs_calculo}, huso {finca.huso_utm}). Sobre
            el elipsoide sale {formatoHa(finca.superficie_geodesica_ha)} (
            {diferencia >= 0 ? "+" : "−"}
            {formatoNumero(Math.abs(diferencia), 3)} %).
          </dd>
          <dt>Consulta al Catastro</dt>
          <dd>
            {capa ? (
              <>
                {etiquetaEstado(capa.estado).texto}
                {capa.consultada_en && ` · ${formatoFecha(capa.consultada_en)}`}
                {capa.detalle && <code className="codigo">{capa.detalle}</code>}
              </>
            ) : (
              "—"
            )}
          </dd>
          {finca.suma_pct_finca !== null && (
            <>
              <dt>Suma del % de la finca</dt>
              <dd>{formatoPct(finca.suma_pct_finca, 3)}</dd>
            </>
          )}
        </dl>
        {capa && capa.estado !== "pendiente" && capa.estado !== "fallida" && (
          <button
            type="button"
            className="boton boton-secundario boton-chico"
            onClick={onReanalizar}
            disabled={reanalizando}
          >
            Repetir la consulta al Catastro
          </button>
        )}
      </details>
    </article>
  );
}
