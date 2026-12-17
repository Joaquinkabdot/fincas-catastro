import "maplibre-gl/dist/maplibre-gl.css";

import {
  type GeoJSONSource,
  Map as MapaGL,
  type MapLayerMouseEvent,
  NavigationControl,
  Popup,
  ScaleControl,
  setWorkerUrl,
} from "maplibre-gl";
import urlWorker from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import { useEffect, useRef, useState } from "react";

import { AZUL_OSCURO, DEGRADADO_LEYENDA, paradasRampa } from "../colores";
import { COLECCION_VACIA, coleccionParcelas, limites, type PropiedadesParcela } from "../geo";
import { estadoCatastro, formatoHa, formatoPct } from "../textos";
import type { Finca } from "../tipos";
import { IconoTono } from "./Iconos";

// MapLibre busca su worker junto a su propio módulo, pero Vite lo empaqueta en otro sitio:
// se le indica la URL explícitamente (sirve igual en desarrollo y en la build).
setWorkerUrl(urlWorker);

export interface Enfoque {
  refcat: string;
  /** Cambia en cada clic, para poder encuadrar dos veces la misma parcela. */
  vez: number;
}

interface Props {
  finca: Finca | null;
  resaltada: string | null;
  onResaltar: (refcat: string | null) => void;
  enfoque: Enfoque | null;
}

type Fondo = "mapa" | "ortofoto";

// Mapas del IGN (WMTS, rejilla de Google) y cartografía del Catastro (WMS). Todos admiten CORS.
const wmtsIgn = (servicio: string, capa: string) =>
  `https://www.ign.es/wmts/${servicio}?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=${capa}` +
  "&STYLE=default&FORMAT=image/jpeg&TILEMATRIXSET=GoogleMapsCompatible" +
  "&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}";
const WMS_CATASTRO =
  "https://ovc.catastro.meh.es/Cartografia/WMS/ServidorWMS.aspx?SERVICE=WMS&REQUEST=GetMap" +
  "&VERSION=1.1.1&LAYERS=Catastro&STYLES=&SRS=EPSG:3857&BBOX={bbox-epsg-3857}" +
  "&WIDTH=256&HEIGHT=256&FORMAT=image/png&TRANSPARENT=true";
const IGN = '© <a href="https://www.ign.es" target="_blank" rel="noreferrer">Instituto Geográfico Nacional</a>';

const PENINSULA: [[number, number], [number, number]] = [
  [-9.4, 35.9],
  [4.4, 43.8],
];

const TEXTOS_MAPA: Record<string, string> = {
  "AttributionControl.ToggleAttribution": "Mostrar u ocultar los créditos",
  "AttributionControl.MapFeedback": "Opinar sobre el mapa",
  "Map.Title": "Mapa",
  "NavigationControl.ZoomIn": "Acercar",
  "NavigationControl.ZoomOut": "Alejar",
  "NavigationControl.ResetBearing": "Orientar al norte",
  "Popup.Close": "Cerrar",
  "CooperativeGesturesHandler.WindowsHelpText": "Usa Ctrl + rueda del ratón para acercar el mapa",
  "CooperativeGesturesHandler.MacHelpText": "Usa ⌘ + rueda del ratón para acercar el mapa",
  "CooperativeGesturesHandler.MobileHelpText": "Usa dos dedos para mover el mapa",
};

/** En pantallas estrechas el mapa va dentro de una página que se desplaza con un dedo. */
const CONSULTA_MOVIL = "(max-width: 959px)";

export function Mapa({ finca, resaltada, onResaltar, enfoque }: Props) {
  const contenedor = useRef<HTMLDivElement>(null);
  const mapa = useRef<MapaGL | null>(null);
  const [listo, setListo] = useState(false);
  const [fondo, setFondo] = useState<Fondo>("mapa");
  const [verCatastro, setVerCatastro] = useState(false);
  const [sinMapa, setSinMapa] = useState(false);

  // Parcela marcada en el mapa (por su «id») como resaltada o como seleccionada.
  const resaltadaId = useRef<number | null>(null);
  const seleccionada = useRef<number | null>(null);

  // Los manejadores del mapa se registran una vez: leen siempre la última versión de las props.
  const alResaltar = useRef(onResaltar);
  const fincaActual = useRef(finca);
  useEffect(() => {
    alResaltar.current = onResaltar;
    fincaActual.current = finca;
  });

  // Crear el mapa (una sola vez).
  useEffect(() => {
    const elemento = contenedor.current;
    if (!elemento) return;
    let m: MapaGL;
    try {
      m = new MapaGL({
        container: elemento,
        style: {
          version: 8,
          sources: {
            "ign-base": {
              type: "raster",
              tiles: [wmtsIgn("ign-base", "IGNBaseTodo")],
              tileSize: 256,
              maxzoom: 19,
              attribution: IGN,
            },
            pnoa: {
              type: "raster",
              tiles: [wmtsIgn("pnoa-ma", "OI.OrthoimageCoverage")],
              tileSize: 256,
              maxzoom: 19,
              attribution: `Ortofoto PNOA ${IGN}`,
            },
            catastro: {
              type: "raster",
              tiles: [WMS_CATASTRO],
              tileSize: 256,
              attribution:
                '© <a href="https://www.sedecatastro.gob.es" target="_blank" rel="noreferrer">Dirección General del Catastro</a>',
            },
          },
          layers: [
            { id: "fondo", type: "background", paint: { "background-color": "#eef0ec" } },
            { id: "ign-base", type: "raster", source: "ign-base" },
            { id: "pnoa", type: "raster", source: "pnoa", layout: { visibility: "none" } },
            { id: "catastro", type: "raster", source: "catastro", layout: { visibility: "none" } },
          ],
        },
        bounds: PENINSULA,
        fitBoundsOptions: { padding: 16 },
        maxZoom: 20,
        attributionControl: { compact: true },
        dragRotate: false,
        pitchWithRotate: false,
        touchPitch: false,
        locale: TEXTOS_MAPA,
      });
    } catch {
      setSinMapa(true);
      return;
    }
    m.touchZoomRotate.disableRotation();
    m.keyboard.disableRotation();
    m.addControl(new NavigationControl({ showCompass: false }), "top-right");

    // En el móvil la leyenda va debajo del mapa: la escala pasa a la esquina inferior
    // izquierda, que queda libre, y no tapa la finca junto a la atribución.
    const movil = window.matchMedia(CONSULTA_MOVIL);
    let escala: ScaleControl | null = null;
    const ajustarAlTamano = () => {
      if (movil.matches) m.cooperativeGestures.enable();
      else m.cooperativeGestures.disable();
      if (escala) m.removeControl(escala);
      escala = new ScaleControl({ unit: "metric" });
      m.addControl(escala, movil.matches ? "bottom-left" : "bottom-right");
    };
    ajustarAlTamano();
    movil.addEventListener("change", ajustarAlTamano);

    const globo = new Popup({
      closeButton: false,
      closeOnClick: false,
      offset: 14,
      maxWidth: "280px",
      className: "globo-mapa",
    });
    const mostrar = (e: MapLayerMouseEvent) => {
      const rasgo = e.features?.[0];
      if (!rasgo) return;
      const p = rasgo.properties as PropiedadesParcela;
      m.getCanvas().style.cursor = "pointer";
      alResaltar.current(p.refcat);
      globo.setLngLat(e.lngLat).setDOMContent(contenidoGlobo(p)).addTo(m);
    };
    const ocultar = () => {
      m.getCanvas().style.cursor = "";
      alResaltar.current(null);
      globo.remove();
    };
    // Un clic (o un toque en el móvil, donde no hay «hover») deja la parcela seleccionada.
    const tocar = (e: MapLayerMouseEvent) => {
      mostrar(e);
      const id = e.features?.[0]?.id;
      marcar(m, seleccionada, "seleccionada", typeof id === "number" ? id : null);
    };

    m.on("load", () => {
      prepararCapas(m);
      m.on("mousemove", "parcelas-relleno", mostrar);
      m.on("mouseleave", "parcelas-relleno", ocultar);
      m.on("click", "parcelas-relleno", tocar);
      m.on("click", (e) => {
        const tocadas = m.queryRenderedFeatures(e.point, { layers: ["parcelas-relleno"] });
        if (tocadas.length > 0) return;
        ocultar();
        marcar(m, seleccionada, "seleccionada", null);
      });
      setListo(true);
    });

    // El contenedor cambia de tamaño sin que cambie la ventana (p. ej. al aparecer en el móvil).
    const observador = new ResizeObserver(() => m.resize());
    observador.observe(elemento);
    mapa.current = m;

    return () => {
      observador.disconnect();
      movil.removeEventListener("change", ajustarAlTamano);
      globo.remove();
      m.remove();
      mapa.current = null;
      setListo(false);
    };
  }, []);

  // Datos de la finca y de sus parcelas.
  const parcelas = finca?.parcelas;
  const maximo = Math.max(0, ...(parcelas ?? []).map((p) => p.pct_finca));
  useEffect(() => {
    const m = mapa.current;
    if (!m || !listo) return;
    const lista = finca?.parcelas ?? [];
    fuente(m, "finca")?.setData(
      finca ? { type: "Feature", geometry: finca.geometria, properties: {} } : COLECCION_VACIA,
    );
    fuente(m, "parcelas")?.setData(coleccionParcelas(lista, "geometria"));
    fuente(m, "parcelas-completas")?.setData(coleccionParcelas(lista, "geometria_parcela"));
    // Los «id» son posiciones en la lista: con datos nuevos, las marcas anteriores no valen.
    m.removeFeatureState({ source: "parcelas" });
    resaltadaId.current = null;
    seleccionada.current = null;
    const mayor = Math.max(0, ...lista.map((p) => p.pct_finca));
    m.setPaintProperty(
      "parcelas-relleno",
      "fill-color",
      mayor > 0
        ? ["interpolate", ["linear"], ["get", "pct_finca"], ...paradasRampa(mayor)]
        : AZUL_OSCURO,
    );
  }, [finca, listo]);

  // Encuadre: solo cuando se abre otra finca, no en cada refresco mientras se consulta.
  const encuadrada = useRef<number | null>(null);
  const idFinca = finca?.id ?? null;
  useEffect(() => {
    const m = mapa.current;
    if (!m || !listo) return;
    if (idFinca === null) {
      encuadrada.current = null;
      return;
    }
    if (encuadrada.current === idFinca) return;
    const zona = limites([fincaActual.current?.geometria]);
    if (zona) {
      m.fitBounds(zona, {
        padding: margenes(m),
        maxZoom: 17,
        duration: encuadrada.current === null ? 0 : 800,
      });
    }
    encuadrada.current = idFinca;
  }, [idFinca, listo]);

  // Parcela resaltada (al pasar por encima) desde la tabla o desde el propio mapa.
  useEffect(() => {
    const m = mapa.current;
    if (!m || !listo) return;
    const i = (parcelas ?? []).findIndex((p) => p.refcat === resaltada);
    marcar(m, resaltadaId, "resaltada", i >= 0 ? i : null);
  }, [resaltada, parcelas, listo]);

  // «Ver en el mapa» desde la tabla: encuadra la parcela y la deja seleccionada.
  useEffect(() => {
    const m = mapa.current;
    if (!m || !listo || !enfoque) return;
    const lista = fincaActual.current?.parcelas ?? [];
    const i = lista.findIndex((p) => p.refcat === enfoque.refcat);
    const zona = limites([lista[i]?.geometria]);
    if (!zona) return;
    marcar(m, seleccionada, "seleccionada", i);
    m.fitBounds(zona, { padding: margenes(m), maxZoom: 18, duration: 600 });
    if (window.matchMedia(CONSULTA_MOVIL).matches) {
      m.getContainer().scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [enfoque, listo]);

  // Mapa base, ortofoto y cartografía del Catastro.
  useEffect(() => {
    const m = mapa.current;
    if (!m || !listo) return;
    m.setLayoutProperty("ign-base", "visibility", fondo === "mapa" ? "visible" : "none");
    m.setLayoutProperty("pnoa", "visibility", fondo === "ortofoto" ? "visible" : "none");
    m.setLayoutProperty("catastro", "visibility", verCatastro ? "visible" : "none");
    m.setPaintProperty("parcelas-completas", "line-color", colorParcelaEntera(fondo));
  }, [fondo, verCatastro, listo]);

  const pendiente = finca !== null && estadoCatastro(finca) === "pendiente";

  return (
    <div className="mapa">
      <div
        ref={contenedor}
        className="mapa-lienzo"
        role="region"
        aria-label="Mapa de la finca y de sus parcelas. Las cifras están en la tabla."
      />
      {sinMapa && (
        <div className="mapa-sin-webgl">
          <p>
            Este navegador no puede dibujar el mapa (necesita WebGL). Las cifras de la finca están
            en la tabla.
          </p>
        </div>
      )}
      <div className="mapa-capas" role="group" aria-label="Capas del mapa">
        <div className="segmentado">
          <button type="button" aria-pressed={fondo === "mapa"} onClick={() => setFondo("mapa")}>
            Mapa
          </button>
          <button
            type="button"
            aria-pressed={fondo === "ortofoto"}
            onClick={() => setFondo("ortofoto")}
          >
            Ortofoto
          </button>
        </div>
        <label className="interruptor">
          <input
            type="checkbox"
            checked={verCatastro}
            onChange={(e) => setVerCatastro(e.target.checked)}
          />
          Catastro
        </label>
      </div>
      {!finca && !sinMapa && (
        <div className="mapa-pista">
          <p>Elige una finca de la lista o da de alta una nueva para verla aquí con sus parcelas.</p>
        </div>
      )}
      {pendiente && (
        <div className="mapa-estado">
          <IconoTono tono="pendiente" tamano={16} />
          Consultando el Catastro…
        </div>
      )}
      {finca && <Leyenda maximo={maximo} hayParcelas={maximo > 0} fondo={fondo} />}
    </div>
  );
}

function Leyenda({
  maximo,
  hayParcelas,
  fondo,
}: {
  maximo: number;
  hayParcelas: boolean;
  fondo: Fondo;
}) {
  return (
    <div className="leyenda">
      {hayParcelas && (
        <div className="leyenda-rampa">
          <p className="leyenda-titulo">Parte de la finca en cada parcela</p>
          <div className="leyenda-barra" style={{ background: DEGRADADO_LEYENDA }} />
          <div className="leyenda-marcas">
            <span>0 %</span>
            <span>{formatoPct(maximo, 1)}</span>
          </div>
        </div>
      )}
      <ul className="leyenda-lineas">
        <li>
          <span className="simbolo simbolo-finca" aria-hidden="true" />
          Límite de la finca
        </li>
        {hayParcelas && (
          <li>
            <SimboloParcela fondo={fondo} />
            Parcela catastral completa
          </li>
        )}
      </ul>
    </div>
  );
}

/** La línea discontinua tal como se ve en el mapa: sobre la ortofoto es blanca, así que
 * la muestra lleva un fondo oscuro para que se vea sobre la leyenda blanca. */
function SimboloParcela({ fondo }: { fondo: Fondo }) {
  return (
    <svg className="simbolo-muestra" width="24" height="12" viewBox="0 0 24 12" aria-hidden="true">
      {fondo === "ortofoto" && <rect width="24" height="12" rx="2" fill="#56603f" />}
      <line
        x1="2"
        y1="6"
        x2="22"
        y2="6"
        stroke={colorParcelaEntera(fondo)}
        strokeWidth="2"
        strokeDasharray="4 3"
      />
    </svg>
  );
}

function colorParcelaEntera(fondo: Fondo): string {
  return fondo === "ortofoto" ? "#ffffff" : AZUL_OSCURO;
}

function fuente(m: MapaGL, id: string): GeoJSONSource | undefined {
  return m.getSource(id) as GeoJSONSource | undefined;
}

/** Pasa la marca `clave` (resaltada o seleccionada) a la parcela `id`; con `null` la quita. */
function marcar(
  m: MapaGL,
  actual: { current: number | null },
  clave: "resaltada" | "seleccionada",
  id: number | null,
) {
  if (actual.current === id) return;
  if (actual.current !== null) {
    m.setFeatureState({ source: "parcelas", id: actual.current }, { [clave]: false });
  }
  actual.current = id;
  if (id !== null) m.setFeatureState({ source: "parcelas", id }, { [clave]: true });
}

/** Márgenes al encuadrar: dejan sitio a los controles y, en escritorio, a la leyenda. */
function margenes(m: MapaGL) {
  const estrecho = m.getContainer().clientWidth < 600;
  return estrecho
    ? { top: 60, right: 52, bottom: 64, left: 24 }
    : { top: 72, right: 64, bottom: 150, left: 64 };
}

function prepararCapas(m: MapaGL) {
  for (const id of ["parcelas-completas", "parcelas", "finca"]) {
    m.addSource(id, { type: "geojson", data: COLECCION_VACIA });
  }
  // Parcela entera (también la parte fuera de la finca), discontinua para no confundirla.
  m.addLayer({
    id: "parcelas-completas",
    type: "line",
    source: "parcelas-completas",
    paint: {
      "line-color": AZUL_OSCURO,
      "line-width": 1.5,
      "line-dasharray": [3, 2],
      "line-opacity": 0.9,
    },
  });
  // Parte de cada parcela dentro de la finca, coloreada según el % de la finca que ocupa.
  // La resaltada (ratón encima) o seleccionada (clic, toque o «Ver en el mapa») se ve más opaca.
  m.addLayer({
    id: "parcelas-relleno",
    type: "fill",
    source: "parcelas",
    paint: {
      "fill-color": AZUL_OSCURO,
      "fill-opacity": [
        "case",
        [
          "any",
          ["boolean", ["feature-state", "resaltada"], false],
          ["boolean", ["feature-state", "seleccionada"], false],
        ],
        0.95,
        0.72,
      ],
    },
  });
  // Separación blanca entre parcelas; la resaltada o seleccionada, con borde oscuro.
  m.addLayer({
    id: "parcelas-borde",
    type: "line",
    source: "parcelas",
    paint: {
      "line-color": [
        "case",
        [
          "any",
          ["boolean", ["feature-state", "resaltada"], false],
          ["boolean", ["feature-state", "seleccionada"], false],
        ],
        "#191919",
        "#ffffff",
      ],
      "line-width": [
        "case",
        [
          "any",
          ["boolean", ["feature-state", "resaltada"], false],
          ["boolean", ["feature-state", "seleccionada"], false],
        ],
        3,
        1.2,
      ],
    },
  });
  // Límite de la finca: línea oscura con halo blanco, legible sobre el mapa y la ortofoto.
  m.addLayer({
    id: "finca-halo",
    type: "line",
    source: "finca",
    layout: { "line-join": "round" },
    paint: { "line-color": "#ffffff", "line-width": 6, "line-opacity": 0.9 },
  });
  m.addLayer({
    id: "finca-linea",
    type: "line",
    source: "finca",
    layout: { "line-join": "round" },
    paint: { "line-color": "#191919", "line-width": 2.5 },
  });
}

function contenidoGlobo(p: PropiedadesParcela): HTMLElement {
  const caja = document.createElement("div");
  const titulo = document.createElement("strong");
  titulo.textContent = p.refcat;
  caja.append(
    titulo,
    ...[
      `${formatoHa(p.ha_dentro)} dentro de la finca`,
      `${formatoPct(p.pct_finca)} de la finca`,
      `${formatoPct(p.pct_parcela)} de la parcela`,
    ].map((texto) => {
      const linea = document.createElement("span");
      linea.textContent = texto;
      return linea;
    }),
  );
  return caja;
}
