# Fincas y Catastro · prueba técnica Full Stack

Alta de fincas forestales: se valida la geometría y su sistema de coordenadas, se calcula la
superficie y se cruza con las parcelas reales del Catastro. Si el Catastro falla, la finca se
guarda igualmente, con el motivo del fallo, y el análisis se puede repetir más tarde.

<p>
  <img src="docs/captura-escritorio.png" width="73%" alt="Ficha de Los Pinarejos en el escritorio: superficie, tabla de parcelas y mapa con las 14 parcelas coloreadas">
  <img src="docs/captura-movil.png" width="24%" alt="La misma ficha en un móvil: el mapa arriba y los datos debajo">
</p>

| Entregable | Dónde |
|---|---|
| Parte A: respuestas, con el formato del enunciado | [`resultados.json`](resultados.json) |
| Parte A: cómo se han calculado y comprobado | [`RESULTADOS.md`](RESULTADOS.md) |
| Parte B: cálculo y API (Python, FastAPI) | [`backend/`](backend/) |
| Parte B: interfaz (React, MapLibre) | [`frontend/`](frontend/) |
| Uso de la IA | [`AI_LOG.md`](AI_LOG.md) |
| Integración continua | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |

## Puesta en marcha

### Con Docker (API, web y PostgreSQL)

```bash
docker compose up --build
```

La web y la API quedan en <http://localhost:8000>, y la documentación interactiva de la API en
<http://localhost:8000/docs>.

Para simular que el Catastro no responde, se apunta `CATASTRO_WFS_URL` a un puerto cerrado. Las
fincas se guardan entonces con la capa `catastro` en estado `fallida` y el motivo:

```bash
CATASTRO_WFS_URL=http://127.0.0.1:9/wfs docker compose up --build
```

```powershell
$env:CATASTRO_WFS_URL = "http://127.0.0.1:9/wfs"; docker compose up --build
```

Al volver a arrancar sin la variable (en PowerShell, quitándola antes con
`Remove-Item Env:CATASTRO_WFS_URL`), el botón «Volver a consultar el Catastro» de la ficha (o
`POST /fincas/{id}/analisis`) completa el análisis.

### Sin Docker

Hace falta Python 3.11 o posterior y Node 20.19 o posterior. Primero, la API:

```bash
python -m venv .venv
source .venv/bin/activate        # en Windows: .venv\Scripts\activate
pip install -e "./backend[dev]"
cd backend
uvicorn fincas.api:app --reload  # http://127.0.0.1:8000/docs
```

Sin `DATABASE_URL` usa SQLite, en el fichero `fincas.db` de la carpeta desde la que se arranca.
Para usar PostgreSQL: `DATABASE_URL=postgresql://usuario:clave@localhost:5432/fincas`.

Después, la web, en otra terminal:

```bash
cd frontend
npm ci
npm run dev                      # http://localhost:5180
```

En desarrollo, Vite reenvía `/fincas` y `/salud` a la API en `http://127.0.0.1:8000`.

Para servir la web compilada desde la propia API, como hace la imagen Docker:

```bash
cd frontend && npm run build
cd ../backend && FINCAS_WEB_DIR=../frontend/dist uvicorn fincas.api:app
```

### Parte A

Desde la raíz del repositorio, con el entorno del backend instalado:

```bash
python -m fincas.parte_a --sin-red  # repite el cálculo con las respuestas guardadas del Catastro
python -m fincas.parte_a            # vuelve a consultar el Catastro y graba sus respuestas
```

Los dos escriben `resultados.json` y `datos/parte_a_detalle.json`. El primero no necesita conexión
y da siempre el mismo resultado. El segundo vuelve a grabar las respuestas en `datos/catastro/`: si
el Catastro ha cambiado alguna parcela desde el 17/12/2026, las cifras pueden variar un poco.
[`RESULTADOS.md`](RESULTADOS.md) explica cada respuesta.

### Tests

```bash
cd backend
pytest                           # sin red: el Catastro se simula con respuestas reales grabadas
ruff check . && ruff format --check .

cd ../frontend
npm run typecheck && npm test && npm run build
```

Con `TEST_DATABASE_URL=postgresql://…`, los tests del backend usan esa base de datos en lugar de
SQLite. Ojo: borran y vuelven a crear sus tablas.

### Variables de entorno

| Variable | Por defecto | Para qué |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./fincas.db` | Base de datos. `postgresql://…` usa el driver psycopg 3. |
| `CATASTRO_WFS_URL` | `http://ovc.catastro.meh.es/INSPIRE/wfsCP.aspx` | WFS de parcelas del Catastro. Sirve para simular fallos. |
| `CATASTRO_TIMEOUT_S` | `20` | Espera máxima, en segundos, para conectar con el Catastro y entre dos trozos de su respuesta (no es un límite total: ver «Limitaciones»). |
| `CATASTRO_TESELA_M` | `500` | Lado de las teselas en que se divide una finca grande, en metros. |
| `CATASTRO_MAX_TESELAS` | `400` | Máximo de peticiones al Catastro por finca. |
| `CATASTRO_CONCURRENCIA` | `4` | Peticiones simultáneas al Catastro por finca. |
| `FINCAS_WEB_DIR` | (vacía) | Carpeta con la web compilada, que la API sirve en `/`. |
| `CORS_ORIGINS` | (vacía) | Orígenes permitidos, separados por comas, si la web está en otro dominio. |
| `TEST_DATABASE_URL` | (vacía) | Base de datos para los tests; si falta, SQLite en una carpeta temporal. |
| `FINCAS_API_URL` | `http://127.0.0.1:8000` | Solo en desarrollo: a dónde reenvía Vite las peticiones a la API. |
| `VITE_API_URL` | (vacía) | Al compilar la web: URL de la API, si no está en el mismo origen. |

## API

| Petición | Respuesta |
|---|---|
| `POST /fincas` con `{"nombre", "geometria" (WKT), "crs"}` | `201` con la finca (y la cabecera `Location`), o `422` con `{"detail"}` |
| `GET /fincas` | `200` con `[{"id", "nombre", "superficie_ha", "estado_catastro", "creada_en"}]` |
| `GET /fincas/{id}` | `200` con la finca, o `404` con `{"detail"}` |
| `POST /fincas/{id}/analisis` | `200`: vuelve a consultar el Catastro, por ejemplo si falló |
| `GET /salud` | `200` con `{"estado": "ok", "version"}` |

Los dos `POST` admiten `?asincrono=true`. Así responden enseguida, con la capa `catastro` en estado
`pendiente`, y consultan el Catastro en segundo plano. La web los usa así: la consulta puede
tardar varios segundos y la ficha muestra mientras tanto «Consultando el Catastro…».

Todos los errores tienen la forma `{"detail": "mensaje"}`, con un mensaje pensado para quien no es
técnico: `422` si la entrada no vale (también si el JSON está mal formado, falta un campo o llega
sin la cabecera `Content-Type: application/json`), `400` si el cuerpo no se puede leer (por
ejemplo, JSON que no está en UTF-8), `404` si la finca no existe, `503` si la base de datos no
responde y `500`, también con `{"detail"}`, ante un error no previsto.

```bash
curl -X POST http://localhost:8000/fincas -H "Content-Type: application/json" -d '{
  "nombre": "Los Pinarejos",
  "geometria": "POLYGON ((577778.48 4455865.50, 578228.48 4455865.50, 578228.48 4456065.50, 578008.48 4456065.50, 578008.48 4456265.50, 577778.48 4456265.50, 577778.48 4455865.50))",
  "crs": "EPSG:23030"
}'
```

Respuesta, recortada: una sola de las 14 parcelas, y las geometrías GeoJSON sustituidas por `{}`:

```json
{
  "id": 1,
  "nombre": "Los Pinarejos",
  "superficie_ha": 13.6001,
  "parcelas": [
    {
      "refcat": "16255A50900041",
      "ha_dentro": 2.7651,
      "pct_finca": 20.3318,
      "pct_parcela": 56.2618,
      "superficie_parcela_ha": 4.9148,
      "superficie_catastro_m2": 49147.0,
      "geometria_catastro_reparada": false,
      "geometria": {},
      "geometria_parcela": {}
    }
  ],
  "capas": [
    {
      "capa": "catastro",
      "estado": "ok",
      "motivo": null,
      "detalle": null,
      "consultada_en": "2026-12-17T20:42:48.976908Z",
      "num_parcelas": 14
    }
  ],
  "crs": "EPSG:23030",
  "superficie_geodesica_ha": 13.6089,
  "huso_utm": 30,
  "crs_calculo": "EPSG:25830",
  "transformacion": {
    "descripcion": "Inverse of UTM zone 30N + ED50 to ETRS89 (12)",
    "precision_m": 0.2,
    "mejor_posible": true,
    "no_disponible": null
  },
  "suma_pct_finca": 100.0,
  "geometria": {},
  "creada_en": "2026-12-17T20:42:47.715652Z",
  "actualizada_en": "2026-12-17T20:42:48.980428Z"
}
```

Además de los campos del contrato, la respuesta dice en qué huso se ha medido, qué
transformación se ha usado y con qué exactitud, la superficie geodésica como control, y las
geometrías en GeoJSON (ETRS89, grados) para el mapa. `motivo` es la explicación para el usuario y
`detalle`, la técnica.

Estados de la capa `catastro`:

| Estado | Cuándo | Parcelas |
|---|---|---|
| `ok` | El Catastro devuelve parcelas y alguna cae dentro de la finca. | las de la finca |
| `vacio` | «No records founded», una colección vacía, o parcelas cerca pero ninguna dentro. | ninguna |
| `fallida` | HTTP distinto de 200, otro `ExceptionReport`, algo que no es XML o no se entiende, una respuesta incompleta, tiempo agotado, sin conexión o con la conexión cortada, una finca que necesitaría más de `CATASTRO_MAX_TESELAS` consultas, o un error interno al cruzarla. | ninguna |
| `pendiente` | Solo en el modo asíncrono, mientras se consulta. | ninguna |

## Cómo funciona

1. **Validación** ([`geometria.py`](backend/src/fincas/geometria.py),
   [`proyecciones.py`](backend/src/fincas/proyecciones.py)). La geometría tiene que ser un
   `POLYGON` o `MULTIPOLYGON` válido y el CRS es obligatorio. Se comprueban los dos a la vez para
   explicar todos los problemas en una sola respuesta.
2. **Paso a ETRS89** ([`proyecciones.py`](backend/src/fincas/proyecciones.py)). Se usa la mejor
   transformación de PROJ para la zona de la finca y se comprueba que la finca cae en España.
3. **Superficie** ([`analisis.py`](backend/src/fincas/analisis.py)). Se mide en ETRS89 / UTM del
   huso del terreno. La superficie geodésica se calcula como control.
4. **Catastro** ([`catastro.py`](backend/src/fincas/catastro.py)). Se piden al WFS INSPIRE las
   parcelas que tocan la finca, por teselas si es grande, y cada respuesta se clasifica en
   `ok`, `vacio` o `fallida`.
5. **Recorte** ([`analisis.py`](backend/src/fincas/analisis.py)). Cada parcela se recorta con el
   polígono exacto de la finca, y se calculan `ha_dentro`, `pct_finca` y `pct_parcela`.
6. **Guardado** ([`api/servicio.py`](backend/src/fincas/api/servicio.py),
   [`api/bd.py`](backend/src/fincas/api/bd.py)). Una tabla `fincas`; las parcelas y las capas
   van en columnas JSONB.

La Parte A ([`parte_a.py`](backend/src/fincas/parte_a.py)) usa exactamente las mismas funciones
que la API.

## Decisiones y por qué

### Stack

- **Python para todo el servidor (FastAPI).** El cálculo tiene que estar en Python (PROJ y
  Shapely), y con la API en el mismo lenguaje la Parte A y la API comparten el código: no hay dos
  implementaciones que puedan dar cifras distintas.
- **PostgreSQL con JSONB, sin PostGIS.** Los cálculos geográficos se hacen en Python, donde se
  controla exactamente qué transformación se usa; la base de datos solo guarda el resultado. Para
  este alcance (alta, listado y detalle por id) PostGIS no aporta nada y añade una dependencia;
  sería el siguiente paso (ver «Con más tiempo»). En desarrollo y en los tests se usa SQLite con
  el mismo modelo, y la CI pasa también todos los tests contra PostgreSQL 17.
- **MapLibre GL JS.** Pinta las parcelas como vectores, permite resaltar una al pasar por encima o
  al elegirla en la tabla, y usa capas públicas sin clave de API: el mapa base y la ortofoto PNOA
  del IGN y, opcionalmente, el WMS del Catastro.

### ED50 → ETRS89

- Se usa la **rejilla NTv2 oficial del IGN** (`es_ign_SPED2ETV2.tif`, «ED50 to ETRS89 (12)»,
  exactitud 0,2 m). Va incluida en el paquete (180 KB, licencia CC BY 4.0), así que el resultado
  no depende de que PROJ pueda descargarla. Sin ella, PROJ usaría una transformación de Helmert
  de 7 parámetros (1,5 m).
- Las transformaciones se piden con `TransformerGroup` **indicando la zona de la finca**: sin ella
  la primera candidata es la de Francia. Nunca se acepta una transformación aproximada
  («ballpark»): si no hay ninguna fiable, la finca se rechaza y se explica por qué.
- **Cataluña.** El ICGC publica una transformación más exacta (EPSG:5166, 0,05 m), pero solo entre
  ED50 / UTM 31N y ETRS89 / UTM 31N, así que no sale entre las candidatas hacia ETRS89 en grados.
  Cuando PROJ avisa de que hay algo mejor que lo disponible, se prueba también ese camino por UTM
  y se usa si es más exacto. Con la rejilla del IGN, la diferencia allí es de unos 17 cm.
- La respuesta dice qué transformación se usó y su exactitud. Si hubiera una mejor que no se puede
  usar (por ejemplo, porque falta su rejilla), lo indica con `mejor_posible: false` y
  `no_disponible`.
- PROJ no es seguro con varios hilos creando y usando transformaciones a la vez: con altas
  simultáneas, alguna no encontraba la rejilla. Las transformaciones se hacen de una en una (un
  cerrojo); un test con 8 hilos lo comprueba.
- Antes de transformar se añaden vértices cada 50 m, para que un lado recto en el sistema de
  origen siga su trazado real en el de destino.
- En Los Pinarejos la transformación mueve cada vértice 235,42 m, y la rejilla y Helmert difieren
  0,185 m (detalle en [`RESULTADOS.md`](RESULTADOS.md)).

### Canarias

ETRS89 no está definido en Canarias: allí el sistema oficial es REGCAN95, y PROJ no tiene una
transformación entre ambos. Por eso:

- REGCAN95 (EPSG:4081 y EPSG:4083) se acepta directamente, sin transformación;
- las coordenadas en ETRS89 o WGS 84 de una finca canaria se toman como REGCAN95, y la respuesta
  lo dice, con una exactitud de 1 m;
- ED50 no existe en Canarias: se rechaza con un mensaje que lo explica;
- toda Canarias se mide en el huso 28, el de su cartografía oficial (la parcela de Tenerife de la
  Parte A reproduce así la superficie del Catastro).

### Superficie

Se mide en **ETRS89 / UTM del huso donde está el terreno** (28 a 31, según la longitud), porque es
como mide el Catastro: con este método, las 16 parcelas de la Parte A reproducen su
`cp:areaValue` dentro del ruido que mete el redondeo de las coordenadas publicadas (±1,4 σ). La
superficie geodésica (sobre el elipsoide GRS80) se devuelve como control.

### Consulta al Catastro

- Con `srsname=EPSG::4258` el **bbox va en orden latitud, longitud**, con punto decimal (con coma,
  el Catastro no da error: contesta «No records founded») y redondeado hacia fuera. Los vértices
  de `gml:posList` también llegan como «latitud longitud» y se les da la vuelta.
- El XML declara `encoding="ISO-8859-1"`, pero los bytes llegan en UTF-8, como dice la cabecera
  HTTP (se ve en las tildes de sus propios comentarios). Se lee como UTF-8 y, solo si no lo es,
  decide la declaración; si no, un mensaje con tildes saldría como «ParÃ¡metro».
- **Teselas.** Medido a mano: 1 km² rural tarda unos 2 s (77 parcelas); 1 km² en el centro de
  Madrid, unos 38 s (1.575 parcelas); un rectángulo de 10 × 11 km no termina en 90 s. No se vio
  límite de número de parcelas por respuesta, pero si el Catastro devolviera menos de las que dice
  que hay (`numberReturned` < `numberMatched`), la capa se marca `fallida` en vez de dar un
  resultado incompleto. Por eso las fincas grandes se consultan en teselas de 500 m, 4 a la vez,
  hasta 400 teselas (unos 100 km²). No se consultan las teselas que no comparten superficie con
  la finca, y una parcela que sale en varias teselas se cuenta una sola vez.
- Las teselas útiles se buscan partiendo el rectángulo de la finca por mitades y descartando lo
  que no la toca. El coste depende de la finca, no de su rectángulo: una finca del tamaño de la
  península se rechaza en menos de un segundo, y dos trozos en extremos opuestos de España son un
  puñado de consultas.
- Si falla una tesela, falla la capa entera: nunca se presenta como completo un resultado parcial.
  Tampoco se espera al resto de teselas: con el Catastro colgado, la respuesta llega en lo que
  tarda en agotarse una espera, no una por cada tanda.
- Un error técnico del servidor del Catastro (`ORA-…`, Java) no se muestra tal cual: el `motivo`
  dice que es un error interno del Catastro y el texto original va en `detalle`.

### Recorte y porcentajes

- Cada parcela se recorta con el **polígono exacto** de la finca, no con su rectángulo, y todo se
  mide en el mismo huso que la finca.
- Se descartan las intersecciones de menos de 1 m² o de menos de 10 cm de anchura media
  (2 × superficie / perímetro). Son parcelas que solo comparten un linde, o astillas entre dos
  lindes digitalizados casi en el mismo sitio, muy por debajo de la precisión de la cartografía
  catastral; con cuatro decimales saldrían como «0,0000 ha». La anchura hace falta porque, a lo
  largo de un linde largo, una astilla de 2 cm pasa de 1 m²: una parcela de Tenerife dada de alta
  como finca mostraba una vecina con 1,12 m² y 2 cm de anchura media. En fincas diminutas los dos
  umbrales bajan al 1 % de la finca (de su superficie y de su anchura media), para no dejarlas sin
  parcelas. A Los Pinarejos no le afecta: su trozo más pequeño tiene 163 m² y el más estrecho,
  5,4 m de anchura media.
- `pct_parcela` usa la superficie de la parcela calculada con su geometría, igual que la finca, y
  no `cp:areaValue`: así, una parcela que está entera dentro da exactamente 100 %.
- Si el Catastro manda una parcela con geometría no válida, se repara para poder recortarla y se
  avisa (`geometria_catastro_reparada`). Es un dato del Catastro; la geometría del usuario nunca se
  repara.

### Entradas no válidas

- **Nunca se repara la geometría del usuario.** Cada reparación automática da una superficie
  distinta (la finca dudosa daría 0, 22.500 o 45.000 según el método) y guardarla en silencio
  sería peor que rechazarla.
- **Nunca se supone el CRS.** Equivocarse de datum mueve la finca cientos de metros y la cruza con
  parcelas que no son.
- Se explican todos los problemas a la vez, en lenguaje llano y con el punto exacto si la
  geometría se cruza consigo misma. También se detectan errores típicos: coordenadas con los ejes
  al revés (latitud y longitud, o norte y este: el mensaje lo dice), metros declarados como grados,
  o un huso equivocado que saca la finca de España (si la deja en Portugal o en el mar, ver
  «Limitaciones»).
- Se rechazan con su motivo, sin llegar a calcular: polígonos o huecos vacíos (`EMPTY`), que
  además tumbaban GEOS; coordenadas `NaN` o infinitas; curvas (`CURVEPOLYGON`, `CIRCULARSTRING`); y
  el carácter NUL en cualquier campo (PostgreSQL no lo guarda, y PROJ dejaba de leer ahí:
  «EPSG:23030» seguido de NUL pasaba por bueno).

### Fallos del Catastro

- La superficie no depende del Catastro, así que la finca se guarda siempre. La capa queda
  `fallida`, con `motivo` en lenguaje llano y `detalle` técnico, y se puede reintentar. También si
  el cruce falla por algo imprevisto (por ejemplo, una respuesta que no se había previsto): la
  finca se guarda con la capa `fallida` en vez de perderse con un `500`.
- Si se repite el análisis y esta vez falla, se quitan las parcelas de la vez anterior: la ficha
  nunca mezcla datos viejos con un estado de error.
- Por defecto, `POST /fincas` espera al Catastro y devuelve la finca completa, que es lo que pide
  el contrato. La web usa el modo asíncrono para no dejar al usuario esperando sin respuesta.
- Los análisis en segundo plano van en sus propios hilos, 4 a la vez, y no en los que atienden las
  peticiones: con el Catastro colgado, una ráfaga de altas no deja a la API sin hilos. No hay cola
  persistente: si la API se reinicia a mitad de un análisis, al arrancar esa finca pasa a
  `fallida` con un motivo que invita a repetirlo.

### Web

- React con TypeScript y Vite, sin librería de componentes ni de rutas: dos pantallas (alta y
  listado; ficha de la finca) con rutas por hash (`#/fincas/1`).
- Las reglas de validación están solo en el servidor, para que haya una sola fuente de verdad (la
  web solo limita el nombre a 200 caracteres, como la API). La web muestra sus mensajes tal cual,
  con los problemas numerados.
- Las parcelas se colorean con una rampa de azules según `pct_finca`, con leyenda, y la tabla
  enlaza cada referencia con la Sede Electrónica del Catastro. Dos ejemplos (Los Pinarejos y la
  finca dudosa) permiten probarla en un clic.
- Probada en el navegador a 375 × 812 (móvil), 1214 × 720, 1440 × 900 y 1920 × 1080, con el
  Catastro funcionando y caído.

### Tests

- Ningún test llama al Catastro real. Un servidor HTTP local imita al WFS con respuestas reales
  grabadas, y simula errores HTTP, tiempos agotados, respuestas que no son XML y un puerto cerrado.
- `resultados.json` se reproduce idéntico desde las respuestas grabadas: lo comprueban un test y la
  CI.
- El JSON se guarda en modo estricto (un `NaN` falla también en SQLite, como fallaría en JSONB) y
  las fechas siempre en UTC, para que SQLite y PostgreSQL se comporten igual.
- La CI ([`ci.yml`](.github/workflows/ci.yml)) pasa ruff y los tests del backend con Python 3.11 y
  3.12, contra SQLite y contra PostgreSQL 17; vuelve a generar la Parte A y comprueba que
  `resultados.json` no cambia; pasa typecheck, tests y build de la web; y levanta
  `docker compose` con el Catastro caído para probar la API de punta a punta.

## Limitaciones conocidas

- **No probado en local: Docker, PostgreSQL y Python 3.11.** En el equipo de desarrollo no había
  Docker, PostgreSQL ni Python 3.11. Esa parte la comprueba la CI de GitHub Actions, que en su
  primera ejecución encontró que pyproj 3.8 no se instala con Python 3.11; con esa versión de
  Python se instala la 3.7.2 (caso 10 de [`AI_LOG.md`](AI_LOG.md)).
- **Fincas muy grandes.** Por encima de 400 teselas (unos 100 km²) la capa queda
  `fallida` con la explicación; el límite se puede subir con `CATASTRO_MAX_TESELAS`. En zonas
  urbanas el Catastro es lento (unos 38 s por km²).
- **«En España» es una comprobación aproximada.** Son dos rectángulos (Península, Baleares, Ceuta
  y Melilla; y Canarias). Una finca en Portugal, Andorra, el sur de Francia, el norte de Marruecos
  o en el mar los pasa, y la capa sale `vacio` porque el Catastro no tiene parcelas allí. Lo mismo
  si un huso equivocado la lleva a Portugal o al mar. Con un contorno de España se afinaría.
- **La espera no es un límite total.** `CATASTRO_TIMEOUT_S` limita cada espera (conectar, y entre
  dos trozos de la respuesta). Un servidor que mandase un byte cada pocos segundos podría alargar
  la consulta: en la prueba, uno que enviaba un byte cada 2 s la alargó 60 s, hasta que cortó. Un
  plazo total cortaría respuestas lentas pero legítimas en zonas urbanas densas.
- **Altas síncronas con el Catastro colgado.** `POST /fincas` sin `asincrono` ocupa uno de los
  hilos de FastAPI (40 por defecto) mientras espera al Catastro. Con decenas de altas síncronas a
  la vez y el Catastro colgado, se ocupan todos y hasta un `GET` espera: en la prueba, con 45, un
  `GET` tardó 24 s. El modo asíncrono, el que usa la web, no tiene este problema (sus análisis van
  en hilos aparte); una cola de trabajos lo resolvería también para el síncrono (ver «Con más
  tiempo»).
- **Astillas.** Los umbrales de 1 m² y 10 cm de anchura media son reglas prácticas: un trozo que
  supere los dos se lista con su superficie aunque sea fruto de la digitalización de los lindes, y
  uno real de menos de 10 cm de ancho no se lista (estaría por debajo de la precisión de los datos).
- **País Vasco y Navarra** tienen catastro foral, que no está en este servicio: allí la capa sale
  `vacio`, y la web lo sugiere como posible causa.
- **Redondeo del Catastro.** El WFS publica los vértices con 6 decimales (unos 10 cm). Eso mete
  un ruido de algunos m² en la superficie de cada parcela (ver [`RESULTADOS.md`](RESULTADOS.md)).
- **Huso de medida.** Se elige por la longitud del terreno. Si el Catastro midiera una parcela
  en el huso de su municipio y no coincidiera, la diferencia sería pequeña (del orden de 0,1 % a
  medio grado del límite entre husos).
- **Segundo plano en memoria.** Los análisis esperan su turno en memoria (4 a la vez), sin
  reintentos automáticos; un reinicio interrumpe los que estén en curso o esperando (quedan
  `fallida` y se pueden repetir). Con el Catastro colgado, la fila avanza despacio: en la prueba,
  45 altas tardaron unos 4 minutos en quedar todas `fallida`.
- **Alcance de la API.** Sin autenticación, sin edición ni borrado, sin paginación en el listado y
  sin migraciones (las tablas se crean al arrancar).
- **Red Natura 2000** (opcional) no está hecho.

## Con más tiempo

- **PostGIS**, con geometrías e índice espacial: buscar fincas por zona, detectar solapes entre
  fincas y servir teselas vectoriales.
- **Una cola de trabajos** (por ejemplo, sobre PostgreSQL) con reintentos y espera creciente ante
  los fallos del Catastro, y una caché de sus respuestas por tesela.
- **Red Natura 2000 como segunda capa**, con la misma estructura en `capas`: qué porcentaje de la
  finca cae en cada ZEC o ZEPA, desde el servicio del Ministerio.
- **Pruebas de punta a punta** de la web con Playwright en la CI, en móvil y escritorio.
- **Más formas de dar de alta una finca:** subir un Shapefile, GeoJSON o KML, o dibujarla en el
  mapa; y poder editarla y borrarla.
- **Migraciones con Alembic** y métricas de latencia y fallos del Catastro.

## Tiempo y alcance

El trabajo principal llevó unas tres horas, el 17/12/2026, con Claude Code (ver
[`AI_LOG.md`](AI_LOG.md)). La sesión empezó a las 19:25 leyendo el enunciado y preparando el
equipo; el primer commit es de las 19:48 y el historial muestra el resto. Después, de las 23:50
del 17/12 a la 1:45 del 18/12, se probó la aplicación desde fuera, como lo haría un evaluador, y
se corrigió lo que salió (caso 9 de `AI_LOG.md`; son los commits de la madrugada del 18/12). La
noche del 18/12, al subir el repositorio a GitHub, la CI encontró dos fallos con Python 3.11, que
se corrigieron (caso 10). Está hecho todo lo obligatorio y, de lo opcional, el análisis en
segundo plano y la CI; falta Red Natura 2000.

## Notas para Windows

En el equipo de desarrollo, Smart App Control bloqueaba algunos binarios nativos sin firmar:

- **Vite 8** (Rolldown) no arrancaba; por eso la web usa **Vite 7**. Si el binario nativo de Rollup
  también está bloqueado, se puede usar su versión WebAssembly sin tocar el repositorio:
  `npm install --no-save rollup@npm:@rollup/wasm-node@4.71.1`.
- **SQLAlchemy** se instaló sin sus extensiones compiladas (en PowerShell):
  `$env:DISABLE_SQLALCHEMY_CEXT = "1"; pip install --force-reinstall --no-deps --no-binary sqlalchemy sqlalchemy==2.1.10`.

En Linux, macOS o Windows sin esa protección no hace falta nada de esto.
