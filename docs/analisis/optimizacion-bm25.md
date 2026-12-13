# Optimización del BM25 en la aplicación

[Volver a Análisis y resultados](README.md)

La búsqueda híbrida con el BM25 en la aplicación tarda casi el doble que la integrada en Qdrant y construye su índice en cada proceso ([Por parámetro](por-parametro.md#búsqueda-híbrida)). Aquí se mide dónde se va ese tiempo y cuánto quita cada optimización, sola y combinada, **sin cambiar el ranking**.

**Resumen:**

- **Por consulta se gana poco.** En Qdrant con `completo`, todo combinado baja de 75 a 65 ms; la densa tarda 35 ms y la integrada, 34 ms.
- **En el arranque y en las actualizaciones se gana mucho.** Guardar el índice en disco baja el arranque de unos 9 s a 1,4 s, y actualizarlo documento a documento cuesta menos de 1 ms por cambio, frente a reconstruirlo entero.
- **La recomendación no cambia:** la híbrida integrada no necesita nada de esto.

## Cómo se midió

[`scripts/experimentos/medir_bm25.py`](../../scripts/experimentos/medir_bm25.py), resultados en `resultados/experimentos/bm25_variantes.json`:

- Qdrant y Chroma, con OpenAI y las dos representaciones (15.000 productos). El proveedor solo cambia los vectores; el BM25 es el mismo.
- Las 24 consultas, 20 repeticiones de cada una, rotando el orden de las variantes (480 mediciones por variante), con el vector de la consulta ya calculado.
- Cada medida de arranque y de disco, 5 veces; se da la mediana.
- Las variantes viven en el script: **la aplicación no cambia**.
- **Mismo ranking:** cada variante tiene que devolver, en las 24 consultas, el mismo top-10 y en el mismo orden que la búsqueda sin optimizar. Todas lo cumplen, en los dos motores y las dos representaciones.

## Dónde se va el tiempo

La búsqueda sin optimizar, paso a paso (mediana, en ms; entre paréntesis, el p95 del BM25):

| Paso | Qdrant · `completo` | Qdrant · `titulo` | Chroma · `completo` | Chroma · `titulo` |
|---|---|---|---|---|
| Búsqueda densa (50 candidatos) | 38 | 38 | 275 | 281 |
| Calcular qué productos pasan el filtro | 3,5 | 3,7 | 2,7 | 2,8 |
| BM25 | 23 (98) | 8,8 (51) | 19 (93) | 7,4 (49) |
| Fusión RRF | 0,2 | 0,2 | 0,1 | 0,1 |

- En Qdrant, el BM25 es el mayor coste añadido, y con `completo` (textos largos) casi triplica al de `titulo`.
- En Chroma, casi todo es la búsqueda densa: el BM25 pesa poco en el total.

## Las variantes

| Variante | Qué cambia |
|---|---|
| Sin optimizar | Lo que hace la aplicación |
| Índice en disco | El índice se guarda y se lee de un fichero en lugar de construirse |
| Filtros precalculados | El conjunto de productos activos de cada marca se calcula una vez, no en cada consulta |
| Paralelo | La búsqueda densa y el BM25 se lanzan a la vez |
| Incremental | Un índice que admite altas y bajas de un documento, sin reconstruirse |
| Paralelo y filtros | Paralelo y filtros precalculados a la vez, con el índice de la aplicación |
| Todo combinado | Incremental, paralelo y filtros precalculados |

Otra opción, **un proceso de larga vida que construye el índice al arrancar**, no cambia la consulta: paga el arranque una vez y después cada búsqueda cuesta como la actual.

## Latencia por consulta

Mediana / p95, en ms:

| Variante | Qdrant · `completo` | Qdrant · `titulo` | Chroma · `completo` | Chroma · `titulo` |
|---|---|---|---|---|
| Densa sola (referencia) | 35 / 62 | 37 / 67 | 276 / 415 | 276 / 452 |
| **Sin optimizar** | **75 / 150** | **59 / 123** | **322 / 489** | **295 / 522** |
| Índice en disco | 69 / 142 | 56 / 106 | 310 / 498 | 293 / 518 |
| Filtros precalculados | 67 / 153 | 50 / 109 | 313 / 501 | 295 / 488 |
| Paralelo | 70 / 150 | 60 / 110 | 317 / 502 | 298 / 525 |
| Incremental | 66 / 162 | 56 / 111 | 308 / 485 | 298 / 526 |
| Paralelo y filtros | 65 / 149 | 56 / 109 | 311 / 479 | 296 / 523 |
| Todo combinado | 65 / 139 | 53 / 110 | 309 / 490 | 293 / 478 |
| Integrada en Qdrant (referencia) | 34 / 62 | 36 / 66 | — | — |

- **Las diferencias pequeñas no son concluyentes.** «Índice en disco» ejecuta el mismo código de consulta que «Sin optimizar» y aun así sale hasta 6 ms más rápida: ese es el orden del ruido de estas mediciones.
- **En Qdrant**, lo mejor recupera unos 10 ms de los 40 que la híbrida de la aplicación añade a la densa con `completo`, y unos 8 de 22 con `titulo` (ahí, con los filtros precalculados).
- **El paralelo aporta mucho menos de lo que sugieren los pasos**: si la búsqueda densa y el BM25 se solaparan del todo, ahorraría más de 20 ms con `completo`, y ahorra unos 5. Una explicación posible es que el BM25 en Python y el cliente de la base de datos se disputan el intérprete (el GIL); no se ha comprobado.
- **En Chroma**, ninguna variante cambia nada apreciable: manda la búsqueda densa.
- **La integrada no devuelve el mismo ranking** que la de la aplicación: es otro BM25, con raíz de palabras, calculado por Qdrant. Su calidad se compara en [Por parámetro](por-parametro.md#búsqueda-híbrida).

## Arranque, memoria y disco

| Medida | Qdrant · `completo` | Qdrant · `titulo` | Chroma · `completo` | Chroma · `titulo` |
|---|---|---|---|---|
| Leer los documentos de la colección | 1,5 s | 0,5 s | 2,2 s | 1,2 s |
| Construir el índice | 7,1 s | 1,2 s | 7,8 s | 0,9 s |
| **Primera consulta de un proceso, sin optimizar** | **8,7 s** | **1,8 s** | **10,1 s** | **2,8 s** |
| Cargar el índice guardado | 1,4 s | 0,3 s | 1,1 s | 0,2 s |
| Guardarlo | 1,9 s | 0,4 s | 1,8 s | 0,4 s |
| Comprobar el recuento de la colección | 11 ms | 13 ms | 18 ms | 18 ms |
| Tamaño del índice en disco | 51 MB | 11 MB | 51 MB | 11 MB |
| Memoria del índice | 223 MB | 43 MB | 223 MB | 43 MB |

## Actualizar el índice

En la aplicación, cualquier escritura descarta el índice, y la búsqueda siguiente vuelve a leer la colección y a construirlo: unos 9 s con `completo`. Con el índice incremental:

| Medida | Qdrant · `completo` | Qdrant · `titulo` | Chroma · `completo` | Chroma · `titulo` |
|---|---|---|---|---|
| Construirlo la primera vez | 6,4 s | 1,0 s | 6,5 s | 0,7 s |
| Alta de un documento | 0,9 ms | 0,12 ms | 0,4 ms | 0,12 ms |
| Baja de un documento | 0,11 ms | 0,01 ms | 0,07 ms | 0,01 ms |

Tras borrar 100 documentos, sus resultados coinciden en las 24 consultas con los de un índice construido desde cero.

## Qué haría falta para usarlo

Nada de esto está en la aplicación. Si hubiera que quedarse con el BM25 en Python (por ejemplo, con Chroma), lo que compensa es lo que toca el arranque y las actualizaciones:

- **Índice en disco:** falta saber cuándo está caducado. El recuento de la colección no basta, porque una actualización no lo cambia; haría falta un número de versión o una marca del último cambio.
- **Índice incremental:** hay que actualizar a la vez los filtros precalculados. Y un proceso de larga vida solo se entera de sus propias escrituras: las de otro proceso habría que avisárselas.
- **No probado:** quitar las palabras muy frecuentes («de», «para») acortaría el BM25, pero cambiaría el ranking, que aquí se quería intacto.

## Limitaciones

- Un solo equipo (i7-6700HQ, 16 GB, Windows 10) y una sola sesión; otros contenedores estaban levantados, sin carga.
- La primera consulta se mide con un cliente nuevo dentro del mismo proceso, con el servidor ya en marcha: no incluye arrancar Python ni importar librerías.
- El arranque con índice guardado no se midió entero: es la carga del fichero más la comprobación.
- El índice en disco se guarda con `pickle`, que solo debe leerse de ficheros propios.
- Con 15.000 productos. Cómo crece con el catálogo, en [Cómo crecen los tiempos](escala.md).
