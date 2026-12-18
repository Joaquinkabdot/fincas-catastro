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
- Con todo terminado, probar la aplicación desde fuera, como lo harían los evaluadores, en vez de
  darla por buena con sus propios tests (ver el caso 9).

Antes de entregar probé yo mismo la web: di de alta Los Pinarejos como si sus coordenadas
estuvieran en ETRS89 (EPSG:25830) y no en ED50, y vi en el mapa la finca desplazada unos 235 m y
cruzada con 16 parcelas en vez de 14.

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
- **Pruebas de caja negra contra la API en marcha**, con fincas reales por toda España contrastadas
  con un cálculo propio, y una **revisión independiente** hecha por otro agente que no veía las
  conclusiones del primero (caso 9).
- **La CI en GitHub**, que prueba lo que no había en el equipo de desarrollo: Python 3.11,
  PostgreSQL y Docker (caso 10).

## Casos en los que la IA se equivocó o se quedó corta

Todos salieron de esas comprobaciones: tests, cuentas independientes, pruebas en el navegador, la
CI o releer el código con calma. Ninguno se habría visto sin comprobarlo.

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

### 9. Lo que encontraron las pruebas desde fuera

Con la entrega ya terminada y los tests en verde, pedí probar la aplicación como lo haría alguien
que no conoce el código. Se hicieron dos cosas en paralelo, contra la API en marcha:

- una batería de comprobaciones automáticas: el contrato, geometrías y sistemas de coordenadas
  raros, fincas reales por toda España (Canarias, Ceuta, Melilla, límites entre husos) comparadas
  con un cálculo propio hecho con PROJ y Shapely por separado, y fallos del Catastro simulados con
  un servidor falso (tiempos agotados, conexiones cortadas, respuestas a medias…);
- una revisión independiente: otro agente de Claude Code, con el enunciado, el README y la
  dirección de la API, sin las conclusiones del primero y con la instrucción de no leer el código
  para diseñar sus pruebas (solo para diagnosticar un fallo ya encontrado).

Después, con las correcciones hechas, se repitió la batería entera y se volvió a probar la web en
el navegador, en el móvil y en el escritorio, con los casos nuevos.

Encontraron fallos que ningún test cubría. Cada uno se comprobó antes de corregirlo (las cifras son
las medidas en esas pruebas) y tiene ahora su test:

- **Una geometría podía tumbar el servidor.** `MULTIPOLYGON (EMPTY, ((…)))` y `POLYGON ((…), EMPTY)`
  pasan por válidas en GEOS, y al densificarlas el proceso moría (violación de acceso): la API
  dejaba de responder. Lo encontró la revisión independiente. Ahora se rechazan antes de tocarlas
  (commit `db9add4`).
- **Altas simultáneas con ED50 daban resultados distintos.** PROJ no es seguro si un hilo crea una
  transformación mientras otro transforma con la rejilla: con varias altas a la vez, alguna no
  encontraba la rejilla y la finca se rechazaba o salía con otra transformación. Lo encontró la
  revisión (12 altas a la vez); con un script, 8 hilos fallaban 1 de cada 5 veces. Se corrigió con
  un cerrojo y un test que falla sin él (commit `b4a2010`).
- **Las fincas enormes ocupaban la API durante minutos.** Para dividir una finca en teselas se
  recorría cada celda de su rectángulo antes de ver que superaba el máximo: 86 s para un cuadrado
  de 300 km de lado, y más cuanto mayor fuese. Y con el Catastro colgado, 16 teselas
  tardaban 80 s en dar «fallida», porque se esperaba a todas aunque ya hubiera fallado una. Además,
  una finca que medía justo 1.500 m (1.500,004 m por el redondeo) se partía en una fila y una
  columna de más. Ahora: menos de 1 s, unos 20 s y las teselas justas (commit `9923353`).
- **La codificación del Catastro, al revés.** El código decía que los bytes seguían la declaración
  del XML (ISO-8859-1). No es así: el servicio real manda UTF-8 con esa declaración, y se veía en
  las tildes de los comentarios de las propias respuestas grabadas en el repositorio. Como los
  mensajes de error reales vistos hasta entonces no llevaban tildes, no se había notado; uno
  simulado salía como «ParÃ¡metro». Se comprobó contra el servicio real el 18/12 (commit
  `9923353`).
- **Cataluña no usaba la mejor transformación.** En Lleida, con ED50 / UTM 31N, las cifras de la
  API diferían del cálculo propio hasta 36 m² y 0,4 puntos en alguna parcela. La API usaba la
  rejilla del IGN (0,2 m), y la del ICGC (0,05 m) solo existe entre proyecciones UTM, así que no
  aparecía entre las candidatas. El README, además, decía que en Cataluña faltaba una rejilla, y no
  era eso (commit `b4a2010`).
- **Errores `500` en texto plano, sin `detail`.** Una geometría con curvas (`CURVEPOLYGON`,
  `COMPOUNDCURVE`…) o una parcela del Catastro con coordenadas `NaN` daban «Internal Server Error»,
  fuera del contrato; en el segundo caso, además, la finca no se guardaba. Ahora son un `422` con
  el motivo, o una capa `fallida` con la finca guardada (commits `db9add4`, `9923353` y `8a01b59`).
- **Detalles de los mensajes.** Un JSON que no está en UTF-8 respondía en inglés; un JSON enviado
  con `curl -d` sin la cabecera de JSON daba un mensaje que no explicaba la causa; con un `NaN` en
  el vértice de cierre, el motivo era «no está cerrado»; algunos motivos de GEOS seguían en
  inglés; y «EPSG:23030» seguido de un carácter NUL se aceptaba porque PROJ deja de leer ahí.
- **Astillas de «0,0000 ha».** En fincas reales de Tenerife y Ourense se listaban vecinas que solo
  compartían una astilla de menos de 1 m², por lindes digitalizados casi en el mismo sitio. El
  umbral pasó de 0,01 m² a 1 m² (commit `de30965`). **La primera corrección se quedó corta:** al
  repetir la batería, la parcela de Tenerife dada de alta como finca aún mostraba una vecina con
  1,12 m², una astilla de 2 cm de ancho a lo largo de un linde largo que ningún umbral de
  superficie distingue de un trozo real. Se añadió la anchura media (menos de 10 cm no cuenta)
  (commit `0b88f91`).
- **Las altas asíncronas compartían los hilos de las peticiones.** Al comprobar una cifra de la
  revisión, con el Catastro colgado, 45 altas asíncronas a la vez (el modo que usa la web)
  ocupaban los hilos de la API con sus análisis, y la más lenta tardó 26 s en responder. Ahora los
  análisis van en un grupo propio de 4 hilos: la más lenta tardó 6,8 s y, pasada la ráfaga,
  mientras los análisis se hacían en fila (unos 4 minutos), el listado no pasó de 0,6 s (commit
  `e0cf4cb`).
- **En la web, la superficie de una finca grande no cabía en su recuadro.** En el móvil, desde unas
  100 ha la cifra ya no cabía en los 136 px del recuadro («194,4105 ha» ocupa 142), y la de una
  finca enorme se salía también en el escritorio. Ahora el tamaño se ajusta a la longitud de la
  cifra y, si no cabe, baja de línea la unidad, nunca un trozo del número (commit `60ccdba`).

Lo que no se ha cambiado, y por qué, está en «Limitaciones conocidas» del README: la comprobación de
«en España» es aproximada, la espera al Catastro no es un plazo total y, con el Catastro colgado,
muchas altas síncronas a la vez ocupan todos los hilos de la API.

### 10. Con Python 3.11, el mínimo del enunciado, no funcionaba

- **Qué pasó.** Las dependencias fijaban `pyproj==3.8.0`, la versión del equipo de desarrollo, que
  tiene Python 3.12. Pero pyproj 3.8 ya exige Python 3.12, y el enunciado pide Python 3.11 o
  superior: con 3.11, la instalación fallaba antes de empezar. Al fijar la 3.7.2 para Python 3.11
  salió un segundo detalle: según la versión, PROJ nombra de forma distinta el paso que ordena los
  ejes («+ axis order change (2D)» o «(with axis order normalized for visualization)»), y
  `parte_a_detalle.json` no se reproducía letra por letra, aunque las cifras y `resultados.json`
  eran idénticos.
- **Cómo se detectó.** Por la CI, al subir el repositorio a GitHub. En el equipo no había Python
  3.11, como avisaba el README, y la CI prueba con 3.11 y con 3.12. La primera ejecución falló al
  instalar con 3.11 (todo lo demás pasó) y la segunda, en 1 de los 199 tests.
- **Qué se cambió.** Con Python 3.11 se instala pyproj 3.7.2, la última versión que lo admite, y
  con 3.12 o posterior, la 3.8.0. Antes de subirlo se comprobó con pip que todas las dependencias
  fijadas se resuelven para Python 3.11. Y el nombre de la transformación se da sin lo que añade
  PROJ por el orden de los ejes, igual con cualquier versión (commits `60e9b91` y `32873c7`). Con
  los dos cambios, la CI pasa entera con Python 3.11 y 3.12.

## Conclusiones

- **Los fallos más peligrosos fueron los silenciosos.** Canarias y el bbox con coma no daban
  error: daban un resultado que parecía razonable. Se encontraron con comprobaciones dirigidas a
  los requisitos y con datos reales, no esperando a que algo fallara.
- **Los tests propios no bastan.** Con todo en verde, probar desde fuera, con entradas que nadie
  había previsto y con otro agente sin las conclusiones del primero, encontró una geometría que
  tumbaba el servidor y un fallo de concurrencia.
- **Las cifras se contrastan con cuentas independientes**, no con el propio código que las
  calcula.
- **La web hay que verla.** Siete de sus fallos no los habría detectado ningún test unitario.
- **Lo que no se puede probar en el equipo, lo prueba la CI.** Sin Python 3.11 en local, fue la
  CI la que vio que la versión mínima del enunciado no funcionaba.
