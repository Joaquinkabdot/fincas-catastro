import type { ReactNode } from "react";

import type { Mensaje } from "../textos";
import { IconoTono } from "./Iconos";

/** Caja de mensaje con icono y título. `children` va debajo del texto (p. ej. un botón). */
export function Aviso({ mensaje, children }: { mensaje: Mensaje; children?: ReactNode }) {
  return (
    <div className={`aviso aviso-${mensaje.tono}`}>
      <IconoTono tono={mensaje.tono} />
      <div className="aviso-cuerpo">
        <p className="aviso-titulo">{mensaje.titulo}</p>
        {mensaje.texto && <p className="aviso-texto">{mensaje.texto}</p>}
        {children}
      </div>
    </div>
  );
}
