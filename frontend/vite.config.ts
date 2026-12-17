/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// En desarrollo, las peticiones a la API se reenvían al backend (uvicorn, puerto 8000).
const api = process.env.FINCAS_API_URL ?? "http://127.0.0.1:8000";
const proxy = { "/fincas": api, "/salud": api };

export default defineConfig({
  plugins: [react()],
  server: { port: 5180, strictPort: true, proxy },
  preview: { port: 5180, strictPort: true, proxy },
  build: {
    // MapLibre ocupa algo más de 1 MB minificado (unos 300 kB comprimido): va en su propio
    // fichero, que el navegador guarda en caché aparte del código de la aplicación.
    chunkSizeWarningLimit: 1200,
    rollupOptions: { output: { manualChunks: { maplibre: ["maplibre-gl"] } } },
  },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
