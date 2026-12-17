/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** URL de la API si no se sirve desde el mismo origen que la web (por defecto, el mismo). */
  readonly VITE_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
