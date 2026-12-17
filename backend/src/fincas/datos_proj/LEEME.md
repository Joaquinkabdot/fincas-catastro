# Rejilla de transformación ED50 → ETRS89

`es_ign_SPED2ETV2.tif` es la rejilla NTv2 oficial del Instituto Geográfico Nacional para pasar de ED50 a ETRS89 en la España peninsular y Baleares (subrejillas PENINSUL y BALEARES). PROJ la usa en la transformación EPSG «ED50 to ETRS89 (12)», con una exactitud nominal de 0,2 m.

- **Origen:** CDN de PROJ (`https://cdn.proj.org/es_ign_SPED2ETV2.tif`), conversión a GeoTIFF del fichero original `SPED2ETV2.gsb` (versión 08012009).
- **Autor y licencia:** © 2009 IGN España (<https://www.ign.es/>), [Creative Commons Reconocimiento 4.0](https://creativecommons.org/licenses/by/4.0/). La licencia va también dentro de los metadatos del propio fichero.
- **SHA-256:** `61896f5d74bdc7c1d5850839ae743b08e19f9a627e8febb4ac93353ded835961`

Se incluye en el repositorio (180 KB) para que el cálculo sea siempre el mismo, sin depender de que PROJ pueda descargar la rejilla en el momento. Sin ella, PROJ usaría una transformación de 7 parámetros (Helmert) con una exactitud de 1,5 m.
