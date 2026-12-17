// Iconos en SVG, siempre decorativos (aria-hidden): el texto de al lado lleva el significado.
import type { Tono } from "../textos";

const base = { viewBox: "0 0 20 20", "aria-hidden": true, focusable: false } as const;

/** Icono de estado. El color nunca va solo: siempre acompaña a una etiqueta. */
export function IconoTono({ tono, tamano = 20 }: { tono: Tono; tamano?: number }) {
  const dims = { width: tamano, height: tamano };
  switch (tono) {
    case "bien":
      return (
        <svg {...base} {...dims}>
          <circle cx="10" cy="10" r="9" fill="#0aac23" />
          <path
            d="m5.8 10.3 2.8 2.8 5.6-5.9"
            fill="none"
            stroke="#fff"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "aviso":
      return (
        <svg {...base} {...dims}>
          <path
            d="M10 2.2 18.6 17.4H1.4Z"
            fill="#fbb315"
            stroke="#fbb315"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
          <path d="M10 7.4v4.4" stroke="#0b0b0b" strokeWidth="2" strokeLinecap="round" />
          <circle cx="10" cy="14.5" r="1.15" fill="#0b0b0b" />
        </svg>
      );
    case "error":
      return (
        <svg {...base} {...dims}>
          <circle cx="10" cy="10" r="9" fill="#dc3c3d" />
          <path d="M10 5.6v5.4" stroke="#fff" strokeWidth="2" strokeLinecap="round" />
          <circle cx="10" cy="14.2" r="1.2" fill="#fff" />
        </svg>
      );
    case "pendiente":
      return (
        <svg {...base} {...dims} className="girando">
          <circle cx="10" cy="10" r="7.5" fill="none" stroke="#d5d8d1" strokeWidth="2.5" />
          <path
            d="M10 2.5a7.5 7.5 0 0 1 7.5 7.5"
            fill="none"
            stroke="#5c5f5a"
            strokeWidth="2.5"
            strokeLinecap="round"
          />
        </svg>
      );
  }
}

export function IconoVolver() {
  return (
    <svg {...base} width={18} height={18}>
      <path
        d="M12.5 4.5 7 10l5.5 5.5"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function IconoExterno() {
  return (
    <svg {...base} width={16} height={16}>
      <path
        d="M8.5 4.5H5a1.5 1.5 0 0 0-1.5 1.5v9A1.5 1.5 0 0 0 5 16.5h9a1.5 1.5 0 0 0 1.5-1.5v-3.5M12 3.5h4.5V8M16.5 3.5 9.5 10.5"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function IconoSiguiente() {
  return (
    <svg {...base} width={18} height={18}>
      <path
        d="M7.5 4.5 13 10l-5.5 5.5"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/** Marca de la aplicación (un pino), en blanco sobre la cabecera. */
export function Marca() {
  return (
    <svg {...base} viewBox="0 0 32 32" width={28} height={28}>
      <path d="M16 4 7.5 16.5h5L8 23h16l-4.5-6.5h5Z" fill="#fff" />
      <rect x="14.4" y="23" width="3.2" height="5" rx="1" fill="#fff" />
    </svg>
  );
}
