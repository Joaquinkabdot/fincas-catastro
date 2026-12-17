import { colorRampa } from "../colores";
import { enlaceSedeCatastro, formatoNumero } from "../textos";
import type { Finca } from "../tipos";
import { IconoExterno } from "./Iconos";

interface Props {
  finca: Finca;
  resaltada: string | null;
  onResaltar: (refcat: string | null) => void;
  onEnfocar: (refcat: string) => void;
}

/**
 * Las cifras de cada parcela. Es también la versión accesible del mapa: cada fila resalta su
 * parcela en el mapa al pasar el ratón o el foco, y el botón la encuadra.
 */
export function TablaParcelas({ finca, resaltada, onResaltar, onEnfocar }: Props) {
  const { parcelas } = finca;
  const maximo = Math.max(0, ...parcelas.map((p) => p.pct_finca));
  const sumaPct = finca.suma_pct_finca ?? parcelas.reduce((suma, p) => suma + p.pct_finca, 0);
  // Total sin redondeos intermedios: la suma de las filas redondeadas podría bailar en el último decimal.
  const haDentro = (finca.superficie_ha * sumaPct) / 100;
  const hayReparadas = parcelas.some((p) => p.geometria_catastro_reparada);

  return (
    <div className="seccion seccion-tabla">
      <div className="tabla-envoltorio">
        <table className="tabla-parcelas">
          <caption>
            Parcelas dentro de la finca
            <span>
              De más a menos superficie dentro. El color es el del mapa: cuanto más oscuro, más
              parte de la finca.
            </span>
          </caption>
          <thead>
            <tr>
              <th scope="col">Referencia catastral</th>
              <th scope="col" className="num">
                Dentro (ha)
              </th>
              <th scope="col" className="num">
                % de la finca
              </th>
              <th scope="col" className="num">
                % de la parcela
              </th>
            </tr>
          </thead>
          <tbody onMouseLeave={() => onResaltar(null)}>
            {parcelas.map((p) => (
              <tr
                key={p.refcat}
                className={p.refcat === resaltada ? "resaltada" : undefined}
                onMouseEnter={() => onResaltar(p.refcat)}
              >
                <th scope="row">
                  <span className="parcela">
                    <button
                      type="button"
                      className="refcat"
                      onClick={() => onEnfocar(p.refcat)}
                      onFocus={() => onResaltar(p.refcat)}
                      onBlur={() => onResaltar(null)}
                      aria-label={`Ver en el mapa la parcela ${p.refcat}${p.geometria_catastro_reparada ? " (geometría corregida, ver nota)" : ""}`}
                      title="Ver en el mapa"
                    >
                      <span
                        className="muestra"
                        style={{ backgroundColor: colorRampa(p.pct_finca, maximo) }}
                        aria-hidden="true"
                      />
                      <span className="refcat-texto">{p.refcat}</span>
                      {p.geometria_catastro_reparada && (
                        <span className="llamada" aria-hidden="true">
                          *
                        </span>
                      )}
                    </button>
                    <a
                      className="enlace-sede"
                      href={enlaceSedeCatastro(p.refcat)}
                      target="_blank"
                      rel="noreferrer"
                      aria-label={`Ficha de ${p.refcat} en la Sede Electrónica del Catastro (se abre en otra pestaña)`}
                      title="Ficha en la Sede Electrónica del Catastro"
                    >
                      <IconoExterno />
                    </a>
                  </span>
                </th>
                <td className="num">{formatoNumero(p.ha_dentro, 4)}</td>
                <td className="num">{formatoNumero(p.pct_finca, 2)}</td>
                <td className="num">{formatoNumero(p.pct_parcela, 2)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">Total</th>
              <td className="num">{formatoNumero(haDentro, 4)}</td>
              <td className="num">{formatoNumero(sumaPct, 2)}</td>
              <td />
            </tr>
          </tfoot>
        </table>
      </div>
      {hayReparadas && (
        <p className="nota">
          * El Catastro publica esa parcela con un límite que no es válido (por ejemplo, que se
          cruza consigo mismo). Se ha corregido solo para poder recortarla. La finca nunca se
          corrige: si no es válida, se rechaza.
        </p>
      )}
    </div>
  );
}
