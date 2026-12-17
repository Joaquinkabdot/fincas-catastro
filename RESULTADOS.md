# Resultados de la Parte A

Las respuestas están en [`resultados.json`](resultados.json), con el formato exacto del enunciado.
Este documento explica cómo se han obtenido y cómo se han comprobado. Las cifras de los cálculos
salen de [`datos/parte_a_detalle.json`](datos/parte_a_detalle.json), que genera el mismo comando.
Los datos del Catastro salen de sus respuestas, guardadas en [`datos/catastro/`](datos/catastro/).

Desde la raíz del repositorio, con el entorno del backend instalado (ver el README):

```bash
python -m fincas.parte_a            # consulta el Catastro y guarda sus respuestas
python -m fincas.parte_a --sin-red  # repite el cálculo con las respuestas guardadas
```

La primera forma guarda cada respuesta del Catastro tal cual llegó. En `manifiesto.json` anota la
URL, la fecha, el código HTTP y el SHA-256 de cada una. La segunda repite el cálculo con esas
respuestas, sin conexión, y da exactamente el mismo `resultados.json`: un test lo comprueba.

Las respuestas usadas son del 17/12/2026 a las 18:56 UTC. El Catastro cambia (la versión actual de
la parcela de Tenerife es del 05/11/2026), así que una consulta futura puede dar cifras algo
distintas.

## Resumen

| Pregunta | Respuesta |
|---|---|
| 1. Superficie de Los Pinarejos | **13,6001 ha** (136.000,6 m² en ETRS89 / UTM 30N) |
| 2. Parcelas que ocupa | **14**. La suma de `pct_finca` es 100 % y la de `ha_dentro`, 13,6001 ha: coincide con la pregunta 1 |
| 3. Parcela de Lugo `27023A14100219` | 18.412,7 m² calculados frente a 18.409 m² del Catastro (+0,020 %) |
| 3. Parcela de Tenerife `38043A01700438` | 1.944.105,3 m² calculados frente a 1.944.084 m² del Catastro (+0,0011 %) |
| 4. Finca dudosa | **No se acepta**: no indica sistema de coordenadas y su límite se cruza consigo mismo |

## 1. Superficie de Los Pinarejos: 13,6001 ha

La finca viene en **ED50 / UTM huso 30** (EPSG:23030). El Catastro trabaja en **ETRS89**, y entre
los dos sistemas cada vértice de esta finca se desplaza **235,42 m**. Sin esa transformación la
finca caería sobre otras parcelas (ver el control de la pregunta 2).

**Qué transformación.** PROJ ofrece varias para pasar de ED50 a ETRS89. Se piden todas con
`TransformerGroup`, indicando la zona de la finca, y se usa la primera:

| Transformación | Exactitud | Uso |
|---|---|---|
| «ED50 to ETRS89 (12)»: rejilla NTv2 oficial del IGN (`es_ign_SPED2ETV2.tif`) | 0,2 m | **la que se usa** |
| «ED50 to ETRS89 (7)»: Helmert de 7 parámetros para España | 1,5 m | solo para comparar |

- La rejilla (180 KB, licencia CC BY 4.0 del IGN) va incluida en el repositorio, así que no hace
  falta descargar nada ni tener conexión para usarla.
- Hay que indicar la zona: sin ella, la primera candidata que propone PROJ es la de **Francia**
  («ED50 to ETRS89 (10)»). Un test lo comprueba.
- Con la transformación de Helmert, los vértices quedarían a 0,185 m como mucho de los de la
  rejilla, y la superficie sería de 135.999,51 m²: 1,1 m² menos.

**En qué proyección se mide.** En **ETRS89 / UTM del huso donde está el terreno**, el 30
(EPSG:25830), porque es como mide el Catastro: la pregunta 3 lo comprueba con 16 parcelas.

**Comprobaciones.**

- En su propio plano, la L mide exactamente 136.000 m² (450 × 200 + 230 × 200). En ETRS89 / UTM 30N
  mide 136.000,6 m². Esta transformación no es una simple traslación: al cambiar de sistema
  también cambia un poco la escala, aquí 4 partes por millón de la superficie.
- La superficie sobre el elipsoide (geodésica, GRS80) es 136.089,15 m², un 0,065 % más. Es lo
  esperado: la finca está a unos 78 km del meridiano central del huso, donde el factor de escala
  UTM es 0,99967. El plano mide, por tanto, 0,99967² ≈ 0,99935 veces la superficie real, es decir,
  un 0,065 % menos.

## 2. Parcelas que ocupa la finca

| refcat | ha_dentro | pct_finca | pct_parcela | Parcela entera (ha) |
|---|---:|---:|---:|---:|
| 16255A50900041 | 2,7651 | 20,3318 | 56,2618 | 4,9148 |
| 16255A50900027 | 1,9451 | 14,3025 | 39,7030 | 4,8993 |
| 16255A50909011 | 1,6971 | 12,4785 | 17,3900 | 9,7590 |
| 16255A50900048 | 1,4590 | 10,7279 | 99,6389 | 1,4643 |
| 16255A50900049 | 1,3255 | 9,7464 | 92,0943 | 1,4393 |
| 16255A50900043 | 1,3144 | 9,6650 | 100,0000 | 1,3144 |
| 16255A50900026 | 1,0920 | 8,0293 | 52,1171 | 2,0953 |
| 16255A50900042 | 0,6885 | 5,0628 | 100,0000 | 0,6885 |
| 16255A50900050 | 0,5919 | 4,3523 | 36,1805 | 1,6360 |
| 16255A50900025 | 0,3674 | 2,7015 | 13,5271 | 2,7161 |
| 16255A50909015 | 0,2984 | 2,1943 | 11,1896 | 2,6671 |
| 16255A50900051 | 0,0209 | 0,1535 | 1,0240 | 2,0380 |
| 16255A51000079 | 0,0183 | 0,1345 | 1,7671 | 1,0352 |
| 16255A51000080 | 0,0163 | 0,1196 | 0,7865 | 2,0682 |
| **Suma** | **13,6001** | **100,0000** | (no tiene por qué sumar 100) | |

La suma de `ha_dentro` y de `pct_finca` está hecha con los valores sin redondear. Con los valores
redondeados a 4 decimales que lleva `resultados.json`, la suma da 13,5999 ha y 99,9999 %: la
diferencia de una diezmilésima es solo el redondeo de 14 valores.

**¿Coincide la suma con la pregunta 1?** Sí: la suma de `ha_dentro` (13,60006 ha) es la superficie de
la finca, con menos de 0,01 m² de diferencia, y `pct_finca` suma 100 %. Es decir, el Catastro
cubre toda la finca, sin huecos ni solapes entre parcelas.

**Cómo se ha calculado.**

1. Se pide al Catastro el rectángulo que envuelve la finca ya en ETRS89. Con `EPSG::4258` el orden
   es **latitud, longitud**:
   `bbox=40.2477209,-2.0867928,40.2513662,-2.0814780` (redondeado hacia fuera, con punto decimal).
2. El Catastro devuelve **19 parcelas** que tocan ese rectángulo. Sus coordenadas
   (`gml:posList`) vienen también como pares «latitud longitud», y se les da la vuelta antes de
   calcular.
3. Cada parcela se recorta con el **polígono exacto** de la finca, no con el rectángulo: solo 14
   tienen superficie dentro de la L. Se descartan las que solo tocan el linde (menos de 0,01 m²
   en común).
4. Todo se mide en EPSG:25830, como en la pregunta 1:
   - `pct_finca` = superficie común / superficie de la finca;
   - `pct_parcela` = superficie común / superficie de la parcela entera.

   La parcela entera se mide igual, a partir de su geometría y no con `cp:areaValue`. Así, una
   parcela que está entera dentro da exactamente 100 %, como `16255A50900042` y
   `16255A50900043`. Con `cp:areaValue`, la `…043` daría 100,03 %.

**Control: qué pasaría sin transformar.** Si se toman las coordenadas ED50 como si ya fueran
ETRS89, que es el error típico, el Catastro devuelve 16 parcelas. Solo 6 son de la lista buena,
**10 son otras**, y solo el 52,3 % de la finca cae sobre las parcelas correctas.

## 3. Parcelas de Lugo y Tenerife

| refcat | Huso | Calculada (m²) | `cp:areaValue` (m²) | Diferencia | Ruido del redondeo (σ) |
|---|---:|---:|---:|---:|---:|
| `27023A14100219` (Lugo) | 29 | 18.412,7 | 18.409 | +3,7 m² (+0,020 %) | 2,7 m² → **+1,4 σ** |
| `38043A01700438` (Tenerife) | 28 | 1.944.105,3 | 1.944.084 | +21,3 m² (+0,0011 %) | 21,0 m² → **+1,0 σ** |

**Cómo se ha calculado.** Se pide cada parcela por su referencia (`STOREDQUERIE_ID=GetParcel`), se
da la vuelta a sus pares «latitud longitud» y se mide en el huso UTM donde está:

- el **29** para la de Lugo (longitud −7,62°);
- el **28** para la de Tenerife (longitud −16,39°). Toda Canarias se trabaja en el 28.

**Por qué no coinciden del todo.**

1. **El Catastro mide en el huso UTM de la parcela.** La diferencia es de 0,020 % y 0,0011 %, y
   cualquier otra forma de medir se aleja mucho más:

   | Forma de medir | Lugo | Tenerife |
   |---|---:|---:|
   | Huso UTM de la parcela (la que se usa) | +0,020 % | +0,0011 % |
   | Sobre el elipsoide (geodésica) | +0,069 % | +0,035 % |
   | Huso 30, el de la Península | +0,34 % | +4,3 % |

   Medir la parcela de Tenerife en el huso 30 la agrandaría en 83.659 m² (más de 8 ha).

2. **Lo que queda es el redondeo de las coordenadas publicadas.** El servicio publica cada vértice
   en grados con 6 decimales, unos 10 cm. Para medir cuánto afecta eso, se ha recalculado cada
   parcela 300 veces moviendo sus vértices al azar dentro de ese redondeo:
   - en la de Lugo (86 vértices), la superficie varía σ = 2,7 m²;
   - en la de Tenerife (1.209 vértices), σ = 21,0 m².

   Las diferencias observadas son de 1,4 σ y 1,0 σ: el redondeo basta para explicarlas. Además,
   `cp:areaValue` es un número entero de m².

3. **Lo mismo pasa con las 14 parcelas de Los Pinarejos.** Su diferencia con `cp:areaValue` está
   entre −1,1 σ y +1,1 σ, unas por encima y otras por debajo. En total, en las 16 parcelas el
   cálculo reproduce la superficie del Catastro tan bien como permiten los datos publicados, sin
   sesgo.

## 4. Finca dudosa: no se acepta

```
POLYGON ((578000 4456000, 578300 4456300, 578300 4456000, 578000 4456300, 578000 4456000))
```

Hay **dos motivos, y cada uno basta**:

1. **No indica el sistema de coordenadas.** Los números parecen UTM del huso 30, pero podrían
   ser ED50 (EPSG:23030) o ETRS89 (EPSG:25830). Aquí los dos están a 235 m, lo bastante para
   cruzarse con otras parcelas (ver el control de la pregunta 2). No se supone ninguno.
2. **La geometría no es válida.** El límite se cruza consigo mismo en el punto (578150, 4456150):
   es una «pajarita». Sus 4 vértices son las esquinas de un cuadrado de 300 × 300 (9 ha si fueran
   metros) con dos vértices intercambiados. Cualquier reparación automática da una superficie
   distinta, y ninguna da esas 9 ha:

   | Qué se hace | Superficie (m² si las coordenadas fueran metros) |
   |---|---:|
   | Calcularla tal cual | 0 (los dos triángulos se anulan) |
   | `make_valid` | 45.000 (los dos triángulos) |
   | `buffer(0)` | 22.500 (un solo triángulo) |
   | Si fuera el cuadrado, con los vértices en orden | 90.000 |

   Repararla en silencio guardaría una superficie probablemente equivocada. Es mejor rechazarla y
   decir por qué, para que quien la dio de alta corrija el orden de los vértices.

El motivo que devuelve el programa, el mismo que da la API con un 422, es:

> La finca tiene 2 problemas: 1) No se indica el sistema de coordenadas (CRS). No lo suponemos: si
> nos equivocamos, la finca se desplaza cientos de metros y se cruza con parcelas que no son.
> Indícalo con su código EPSG, por ejemplo «EPSG:23030» (ED50, huso 30) o «EPSG:25830» (ETRS89,
> huso 30). 2) La geometría no es válida: el límite se cruza consigo mismo en el punto (578150,
> 4456150). No la corregimos automáticamente porque cualquier reparación cambiaría la superficie
> sin avisar; revisa el orden de los vértices.

## Cómo se ha comprobado

- **Reproducible y sin red.** `python -m fincas.parte_a --sin-red` regenera `resultados.json` y
  `datos/parte_a_detalle.json` a partir de las respuestas guardadas del Catastro. Un test
  comprueba que los dos ficheros salen iguales.
- **Cuentas independientes.** La L mide 136.000 m² en su plano. El 0,065 % de diferencia con el
  elipsoide es lo que predice el factor de escala UTM. Las sumas cuadran con la pregunta 1.
- **Transformación.** La rejilla del IGN se compara con la de Helmert (0,185 m de diferencia
  máxima). El control sin transformar confirma que el desplazamiento de 235 m cambia las parcelas.
- **Superficies del Catastro.** Las 16 parcelas reproducen su `cp:areaValue` dentro de ±1,4 σ del
  redondeo de sus coordenadas.
- **Tests.** Los tests del backend (`backend/tests`) usan respuestas reales del Catastro
  guardadas como fixtures, y ninguno llama al Catastro real. Cubren entre otras cosas:
  - el orden latitud/longitud del bbox y de `gml:posList`;
  - el recorte con el polígono exacto;
  - las sumas;
  - el rechazo de la finca dudosa.
