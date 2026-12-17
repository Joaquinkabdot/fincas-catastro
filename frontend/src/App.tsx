import { useCallback, useEffect, useRef, useState } from "react";

import { DetalleFinca } from "./componentes/DetalleFinca";
import { FormularioFinca } from "./componentes/FormularioFinca";
import { Marca } from "./componentes/Iconos";
import { ListaFincas } from "./componentes/ListaFincas";
import { type Enfoque, Mapa } from "./componentes/Mapa";
import { irA, useFinca, useListaFincas, useRuta } from "./datos";
import type { Finca } from "./tipos";

const TITULO = "Fincas · Cruce con el Catastro";

export function App() {
  const ruta = useRuta();
  const idFinca = ruta.vista === "finca" ? ruta.id : null;
  const lista = useListaFincas();
  const detalle = useFinca(idFinca, lista.recargar);
  const [resaltada, setResaltada] = useState<string | null>(null);
  const [enfoque, setEnfoque] = useState<Enfoque | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  const primeraVista = useRef(true);
  const { recargar } = lista;
  const { sembrar } = detalle;

  // Al cambiar de vista: lista al día, scroll arriba y foco en el título (no en la primera carga).
  useEffect(() => {
    setResaltada(null);
    setEnfoque(null);
    if (idFinca === null) void recargar();
    if (primeraVista.current) {
      primeraVista.current = false;
      return;
    }
    window.scrollTo({ top: 0 });
    panel.current?.scrollTo({ top: 0 });
    document.getElementById("titulo-panel")?.focus({ preventScroll: true });
  }, [idFinca, recargar]);

  const nombre = detalle.finca?.nombre;
  useEffect(() => {
    document.title = nombre ? `${nombre} · Fincas` : TITULO;
  }, [nombre]);

  const alCrear = useCallback(
    (finca: Finca) => {
      sembrar(finca);
      irA(`#/fincas/${finca.id}`);
    },
    [sembrar],
  );

  const enfocar = useCallback(
    (refcat: string) => setEnfoque((anterior) => ({ refcat, vez: (anterior?.vez ?? 0) + 1 })),
    [],
  );

  return (
    <div className={`app ${idFinca === null ? "sin-finca" : "con-finca"}`}>
      <header className="cabecera">
        <a className="marca" href="#/">
          <Marca />
          <span className="marca-nombre">Fincas</span>
          <span className="marca-sub">Cruce con el Catastro</span>
        </a>
      </header>
      <main className="principal">
        <div className="panel" ref={panel}>
          {idFinca === null ? (
            <>
              <FormularioFinca onCreada={alCrear} />
              <ListaFincas
                fincas={lista.fincas}
                error={lista.error}
                cargando={lista.cargando}
                onReintentar={() => void recargar()}
              />
            </>
          ) : (
            <DetalleFinca
              finca={detalle.finca}
              error={detalle.error}
              onReintentar={detalle.reintentar}
              onReanalizar={() => void detalle.reanalizar()}
              reanalizando={detalle.reanalizando}
              errorAccion={detalle.errorAccion}
              resaltada={resaltada}
              onResaltar={setResaltada}
              onEnfocar={enfocar}
            />
          )}
        </div>
        <div className="zona-mapa">
          <Mapa
            finca={detalle.finca}
            resaltada={resaltada}
            onResaltar={setResaltada}
            enfoque={enfoque}
          />
        </div>
      </main>
    </div>
  );
}
