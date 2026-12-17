# Uso de la IA

## Herramienta y para qué

He hecho la prueba con **Claude Code**, el agente de programación con IA de Anthropic, trabajando
bajo mi dirección. Lo usé también para pasar el enunciado a
texto y preparar un encargo detallado para el agente que hizo el trabajo:

- **Exploración:** consultar a mano el WFS del Catastro (formato, orden de los ejes, codificación,
  respuestas vacías, tiempos según el tamaño del bbox) y las transformaciones que ofrece PROJ.
- **Implementación:** el cálculo y la API en Python, la web en React, los tests, la CI y Docker.
- **Verificación:** los tests, el contraste de cada cifra de la Parte A con cuentas
  independientes y las pruebas de la web en un navegador, en móvil y en escritorio.
- **Documentación:** los borradores del README, de `RESULTADOS.md` y de este registro.

## Qué decidí yo

El agente planteó las opciones en cada punto de decisión, con sus ventajas e inconvenientes, y yo
elegí:

- **API en Python con FastAPI**, y no en Node: así la API y la Parte A comparten el código de
  cálculo, y no hay dos implementaciones que puedan dar cifras distintas.
- **PostgreSQL con JSONB, sin PostGIS:** los cálculos geográficos se hacen en Python, y para este
  alcance PostGIS añadía una dependencia sin aportar nada.
- **MapLibre GL JS** para el mapa, y no Leaflet: pinta las parcelas como vectores y permite
  resaltarlas al pasar por encima o al elegirlas en la tabla.
- El listón de calidad: que todo quedara impecable, también la web en el móvil (375 × 812) y en el
  escritorio (1214 × 720 y más).

## Cómo se ha comprobado lo que hace la IA

No basta con que el código parezca correcto ni con que el agente diga que funciona. Para dar algo
por bueno:

- **Cifras de la Parte A** contrastadas con cuentas independientes: la L mide 136.000 m² en su
  plano; el factor de escala UTM explica el 0,065 % de diferencia con el elipsoide; las parcelas
  suman la superficie de la finca; la rejilla del IGN se compara con Helmert; y un control sin
  transformar muestra que los 235 m cambian las parcelas.
- **Respuestas del Catastro revisadas a mano**, y grabadas para que la Parte A se pueda repetir sin
  red y dé siempre lo mismo.
- **Tests** con respuestas reales del Catastro y con sus fallos simulados; ninguno depende del
  servicio real.
- **La web, probada en un navegador** a varios tamaños, con el Catastro funcionando y caído.
- **La documentación, releída contra el código**: lo que dice el README tiene que ser lo que hace
  el programa.

## Casos en los que la IA se equivocó o se quedó corta

Todos salieron de esas comprobaciones: tests, cuentas independientes, pruebas en el navegador o
releer el código con calma. Ninguno se habría visto sin comprobarlo.

### 1. Las fincas de Canarias se rechazaban o se transformaban mal

- **Qué pasó.** La primera versión pedía siempre a PROJ la transformación a ETRS89. Pero ETRS89 no
  está definido en Canarias, donde el sistema oficial es REGCAN95, y PROJ no tiene una
  transformación entre ambos. Una finca en REGCAN95 / UTM 28N (EPSG:4083, el sistema oficial de
  las islas), en EPSG:4258 o en EPSG:32628 se rechazaba, y en EPSG:4326 pasaba por una
  transformación pensada para Estonia. Los tests solo probaban Canarias en EPSG:25828, que sí
  funcionaba.
- **Cómo se detectó.** Al repasar el requisito «cualquier finca de España, Canarias incluida», con
  una comprobación dirigida: un mismo cuadrado en Tenerife expresado en 9 sistemas de coordenadas.
- **Qué se cambió.** Un tratamiento propio para Canarias y 8 tests nuevos (commit `c251182`).

### 2. Un bbox con coma decimal no da error: da «sin parcelas»

- **Qué pasó.** En una prueba exploratoria, el bbox se escribió con la configuración regional
  española, con coma decimal. El Catastro no contestó con un error, sino con «No records
  founded», en una zona llena de parcelas. En la aplicación se habría leído como «la finca no
  tiene parcelas».
- **Cómo se detectó.** Cuatro tamaños de bbox distintos daban exactamente la misma respuesta, de
  313 bytes, y la salida mostraba «0,5 km».
- **Qué se cambió.** El bbox se escribe siempre con punto decimal, y un test comprueba la URL exacta
  que se envía.

### 3. Dos fallos de la API que los tests no cubrían

- **Qué pasó.**
  - `GET /fincas/²` daba un error 500: `"²".isdigit()` es cierto, pero `int("²")` falla. Con
    PostgreSQL pasaría lo mismo con un id mayor que 2.147.483.647.
  - Una finca con un CRS sin código EPSG (por ejemplo, un WKT propio) se guardaba solo con el
    nombre del CRS, que no se puede volver a leer. El reanálisis fallaba y, en el modo asíncrono
    que usa la web, fallaba ya el primer análisis.
- **Cómo se detectó.** Al releer el código para escribir el README. Se confirmó con un script,
  compilando la consulta con el dialecto de PostgreSQL (el id va como `::INTEGER`), y con tests
  nuevos que fallan con el código anterior.
- **Qué se cambió.** Commit `13b5fff`.

### 4. Fechas sin zona horaria con SQLite

- **Qué pasó.** SQLite no guarda la zona horaria: la API devolvía `creada_en` sin la «Z» y la web
  mostraba «Guardada 20:42» junto a «consultada 21:42».
- **Cómo se detectó.** Probando la web en el navegador; ningún test lo cubría.
- **Qué se cambió.** Un tipo de columna que guarda y devuelve siempre UTC, con su test (commit
  `db9ed5f`).

### 5. Una cifra equivocada en el borrador de `RESULTADOS.md`

- **Qué pasó.** Decía que medir la parcela de Tenerife en el huso 30 la agrandaba 43.681 m², y son
  83.659 m². También decía que «todas las cifras» salían de `parte_a_detalle.json`, y no era así.
- **Cómo se detectó.** Repasando cada cifra del documento contra `parte_a_detalle.json` antes de
  confirmarlo.

### 6. Suposiciones que desmintieron los tests

- Conectar con un puerto cerrado no da «conexión rechazada» al instante en Windows: tarda unos 2 s
  y acaba en un `ConnectTimeout`, que el código explicaba como «el Catastro ha tardado demasiado».
  Lo detectaron dos tests; ahora se explica como «no se ha podido conectar».
- Al dividir una finca en teselas, `intersects` contaba también las que solo tocan su borde: 8
  consultas en vez de 5 en el test de la finca en L. No se perdían parcelas, pero sobraban
  peticiones. Lo detectó su propio test.
- `from __future__ import annotations` junto con `Annotated[..., Depends(...)]` rompió FastAPI: 27
  tests en rojo al aplicar un cambio que sugería ruff. Lo detectaron los tests al momento.

### 7. Fallos de la web que solo se ven en un navegador

- MapLibre no cargaba con Vite («Worker failed to load»): visto en la consola del navegador.
- Los textos para lectores de pantalla alargaban la página: 1.079 px de alto en una ventana de 720.
- La tabla de parcelas no cabía en el panel a 1214 px y la última columna quedaba cortada.
- En el móvil, tras «Ver en el mapa», la parcela elegida no se distinguía: el resaltado dependía
  de pasar el ratón por encima.
- La muestra «Parcela catastral completa» de la leyenda era blanca y desaparecía sobre la
  ortofoto.
- La escala del mapa tapaba el borde de la finca en el móvil: visto al hacer las capturas del
  README.

### 8. Borradores flojos, corregidos al releerlos

- El primer borrador de `parte_a.py` tenía un campo sin sentido, una constante global modificada
  en caliente y un área de interés escrita a mano.
- La primera prueba de punta a punta de Docker en la CI comprobaba el texto «se cruza», que también
  aparece en el otro motivo de rechazo, y usaba `curl | grep -q`, que con `pipefail` puede fallar
  sin motivo real.

## Conclusiones

- **Los fallos más peligrosos fueron los silenciosos.** Canarias y el bbox con coma no daban
  error: daban un resultado que parecía razonable. Se encontraron con comprobaciones dirigidas a
  los requisitos y con datos reales, no esperando a que algo fallara.
- **Las cifras se contrastan con cuentas independientes**, no con el propio código que las
  calcula.
- **La web hay que verla.** Seis de sus fallos no los habría detectado ningún test unitario.
