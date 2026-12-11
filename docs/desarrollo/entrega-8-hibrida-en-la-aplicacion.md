# Entrega 8: búsqueda híbrida en la aplicación, en tres entornos

## Por qué

La entrega 6 midió que la búsqueda híbrida mejora a la densa, pero la entrega 7 no la recomendó. Su BM25 tenía tres problemas:
- Se calculaba en Python sobre el CSV del catálogo inicial, así que no veía los eventos.
- No aplicaba los filtros de marca ni de productos activos.
- `buscar` y `resultados` no la usaban.

Esta entrega corrige las tres cosas y decide con datos dónde conviene calcular el BM25.

## Qué ofrece cada motor (comprobado en nuestros servidores)

| Motor | Índice disperso / BM25 | Búsqueda híbrida integrada | Cómo se comprobó |
|---|---|---|---|
| Qdrant v1.20.3 | Sí: índice de texto de la payload con puntuación BM25 (`TextQuery`). Calcula la longitud media de los documentos a partir de los datos | Sí: dos `prefetch` (texto y vector), con sus filtros, fusionados con RRF en una sola consulta | Se creó el índice y se consultó con filtros de marca y de activos, tras actualizar y borrar productos. «taladros» encuentra «Taladro» |
| Chroma 1.5.9 (local) | No: «Sparse vector indexing is not enabled in local» | No: «Search operation is not implemented for local executor» | Se pidieron las dos operaciones al servidor; los mensajes son sus respuestas |

Chroma local no admite índices dispersos ni búsqueda híbrida integrada. Solo existen en Chroma Cloud ([documentación](https://docs.trychroma.com/cloud/schema/sparse-vector-search)), y nuestro servidor 1.5.9 rechaza las dos operaciones.
- Que la API `Search` funcione en el Chroma de un solo nodo es una petición abierta desde marzo de 2026 ([#6716](https://github.com/chroma-core/chroma/issues/6716)). A fecha de esta entrega no tiene respuesta del equipo de Chroma.
- Una propuesta externa para cubrir una parte se cerró sin aceptarse ([#7949](https://github.com/chroma-core/chroma/pull/7949)). Solo abarcaba la búsqueda dispersa exacta, sin BM25 ni fusión.

En Qdrant se probaron dos formas de BM25 integrado:

- **El modelo `qdrant/bm25`.** Convierte el texto en un vector disperso en el servidor, con IDF. Funciona, pero la longitud media de los documentos es un parámetro fijo (256 palabras por defecto) que habría que dar a mano. Se descartó.
- **El índice de texto de la payload con puntuación BM25** ([documentación](https://qdrant.tech/documentation/search/text-search/full-text-search/)). Es el que se usa:
  - calcula la longitud media a partir de los datos;
  - admite raíz de palabras en español (stemmer Snowball);
  - ve las actualizaciones y los borrados;
  - se combina con el vector y los filtros en una sola consulta.

## Tres entornos, dos comparaciones

| Entorno | BM25 | Fusión y filtros |
|---|---|---|
| Qdrant · BM25 en la aplicación | Python, sobre lo que hay ahora en la colección | Aplicación |
| Chroma · BM25 en la aplicación | Igual | Aplicación |
| Qdrant · BM25 integrado | Índice de texto de Qdrant | Qdrant, en una sola consulta |

1. **Chroma frente a Qdrant, con el mismo código.** El BM25 y la fusión son idénticos: la diferencia es del motor.
2. **Qdrant con el BM25 en la aplicación frente a Qdrant integrado.** El motor es el mismo: cambia dónde se calculan el BM25 y la fusión.

Los dos BM25 no son iguales, y no se igualan a propósito, porque eso es lo que se compara:
- El de la aplicación es Okapi BM25 (k1 = 1,5, b = 0,75), sin raíz de palabras.
- El de Qdrant usa sus valores por defecto (k = 1,2, b = 0,75) y raíz de palabras en español.

## Qué cambia en el código

- **El texto se guarda en el motor.** La ingesta y los eventos guardan el texto de la representación que se codifica: en la payload en Qdrant, en los metadatos en Chroma. Por eso hay que volver a ingerir. Los embeddings salen de la caché, sin coste.
- **El BM25 de la aplicación trabaja sobre la colección** (`IndiceLexico` en `aurum/hibrido.py`):
  - se construye leyendo la colección;
  - aplica los filtros antes de elegir los candidatos;
  - se invalida con cada escritura de la aplicación;
  - usa un índice invertido, como cualquier BM25 de producción, para que la comparación de latencia sea justa.
- **BM25 integrado en Qdrant.** Un índice de texto en el campo `texto` y una consulta con dos `prefetch`, fusionados con RRF con la misma `k` que la aplicación.
- **`[busqueda] modo` y `[hibrido] bm25`** en `config.toml` eligen la búsqueda de `buscar` y `resultados`. Las opciones `--modo` y `--bm25` las cambian para una orden concreta.
- **`resultados`** escribe un fichero por búsqueda (`resultados_busqueda__densa.csv`, `__hibrida-aplicacion` y `__hibrida-motor`) y, sin sufijo, el de la búsqueda elegida.
- **`eventos`** comprueba la visibilidad también en las búsquedas híbridas, incluida una lectura nueva de la colección, como haría otro proceso.
- **Pruebas** (`tests/test_hibrido_motores.py`). En los tres entornos, el BM25:
  - encuentra por palabra;
  - respeta la marca;
  - no devuelve productos inactivos;
  - ve altas, cambios y bajas.

  Además, Chroma da un error claro si se le pide el BM25 integrado.

## Resultados

El protocolo completo se ejecutó en las 8 configuraciones: 2 motores × 2 modelos × 2 representaciones. Todas las colecciones se ingirieron desde cero.

### Contrato: eventos y filtros

- **Eventos.** No hubo ningún fallo de visibilidad en las 8 configuraciones. Las altas, los cambios y las bajas se ven por identificador, en la búsqueda densa y en las híbridas (en la de la aplicación también desde otro proceso).
- **Filtros.** Las 4 consultas con filtro de marca devuelven 10 resultados, todos de la marca pedida, en todas las configuraciones y con todas las búsquedas: densa, híbrida de la aplicación e híbrida integrada.

Los tres entornos cumplen el contrato. La decisión se toma por calidad, latencia y operación.

### Calidad

nDCG@10 medio en las 8 consultas de desarrollo, con k_rrf = 60:

| Configuración | Densa | BM25 aplicación | BM25 Qdrant | Híbrida aplicación | Híbrida integrada (Qdrant) |
|---|---|---|---|---|---|
| Qdrant · OpenAI · completo | 0,625 | 0,552 | 0,636 | 0,662 | 0,650 |
| Qdrant · OpenAI · título | 0,580 | 0,530 | 0,656 | 0,625 | 0,648 |
| Qdrant · local · completo | 0,526 | 0,552 | 0,636 | 0,585 | 0,645 |
| Qdrant · local · título | 0,540 | 0,530 | 0,656 | 0,633 | 0,654 |
| Chroma · OpenAI · completo | 0,625 | 0,552 | — | 0,662 | — |
| Chroma · OpenAI · título | 0,580 | 0,530 | — | 0,619 | — |
| Chroma · local · completo | 0,526 | 0,552 | — | 0,589 | — |
| Chroma · local · título | 0,540 | 0,530 | — | 0,645 | — |

- **Motores con el mismo código.** Qdrant y Chroma dan prácticamente la misma calidad. Las pequeñas diferencias (0,633 frente a 0,645 con local · título) vienen de que la búsqueda de vecinos es aproximada en los dos motores: el ranking denso que entra en la fusión no es exactamente el mismo.
- **Qdrant: aplicación frente a integrado.**
  - Con OpenAI · completo empatan dentro del ruido de 8 consultas: 0,662 frente a 0,650.
  - En las otras tres configuraciones gana la integrada: con local · completo, 0,645 frente a 0,585.
  - El BM25 de Qdrant, con raíz de palabras en español, supera por sí solo al de la aplicación (0,636–0,656 frente a 0,530–0,552), y en «título» incluso a la búsqueda densa.
- **Estabilidad.** La híbrida integrada da entre 0,645 y 0,654 en las cuatro configuraciones de Qdrant. La densa va de 0,526 a 0,625. Con la híbrida integrada, el modelo y la representación apenas cambian la calidad.
- **Sensibilidad a k_rrf.** La híbrida integrada con OpenAI · completo sube a 0,673 con k_rrf = 10. Se mantiene k = 60 para no ajustar a 8 consultas.

### Latencia

p50 / p95 de cada búsqueda, con el vector de la consulta ya calculado: 80 mediciones tras 3 consultas de calentamiento.

| Configuración | Densa | Híbrida aplicación | Híbrida integrada |
|---|---|---|---|
| Qdrant · OpenAI · completo | 36 / 62 ms | 61 / 122 ms | 35 / 57 ms |
| Qdrant · OpenAI · título | 48 / 139 ms | 46 / 80 ms | 34 / 55 ms |
| Qdrant · local · completo | 33 / 60 ms | 104 / 362 ms | 40 / 111 ms |
| Qdrant · local · título | 32 / 50 ms | 45 / 87 ms | 33 / 61 ms |
| Chroma · OpenAI · completo | 296 / 405 ms | 340 / 838 ms | — |
| Chroma · OpenAI · título | 292 / 567 ms | 325 / 527 ms | — |
| Chroma · local · completo | 318 / 846 ms | 329 / 643 ms | — |
| Chroma · local · título | 333 / 625 ms | 291 / 540 ms | — |

- **La híbrida integrada cuesta lo mismo que la densa**: con OpenAI · completo, 35 ms frente a 36 ms. Qdrant resuelve las dos partes y la fusión en una sola consulta.
- **La híbrida de la aplicación añade el BM25 en Python, una segunda llamada y la fusión**: entre 46 y 104 ms en Qdrant. Además, cada proceso tiene que construir su índice BM25 al arrancar: 2,2 a 3,5 s con «título» y 9,9 a 13,4 s con «completo», con 15 000 documentos.
- **Chroma es entre 6 y 10 veces más lento que Qdrant** en la búsqueda densa, en línea con las unas 7 veces que midió la entrega 5. Con la híbrida, la diferencia la sigue marcando el motor.

### Observación sobre los tiempos de ingesta

Las 8 colecciones se rehicieron desde cero, porque cada producto lleva ahora su texto en la payload y Qdrant necesita además el índice de texto. Los tiempos del paso completo de `ingestar` (dos colecciones, carga del modelo y espera hasta que el índice está listo) parecían ir al revés según el motor:

| Paso completo de `ingestar` | OpenAI (1536 dim.) | Local (384 dim.) |
|---|---|---|
| Qdrant | 188 s | 167 s |
| Chroma | 135 s | 140 s |

El tiempo de escritura de cada colección en el motor (`segundos_ingesta` en `ingesta__<coleccion>.json`) no confirma esa inversión:

| `segundos_ingesta` | OpenAI · título | OpenAI · completo | Local · título | Local · completo |
|---|---|---|---|---|
| Qdrant | 91,0 | 35,7 | 14,4 | 17,3 |
| Chroma | 55,1 | 48,0 | 37,6 | 37,9 |

- En los dos motores, las colecciones del modelo local se escriben antes que las de OpenAI, como cabe esperar con vectores cuatro veces más pequeños. La aparente inversión de Chroma viene del tiempo que el paso dedica a otras cosas aparte de escribir (arranque, carga del modelo, comprobaciones). Ese tiempo no se ha desglosado.
- Qdrant con OpenAI tarda 91 s con «título» y 36 s con «completo», con la misma dimensión y el mismo número de productos. Los datos no explican esa diferencia: es la variabilidad de una sola medición en un equipo que hace otras cosas a la vez.

Por eso los tiempos de ingesta de esta entrega son **orientativos**: una sola medición por colección. Las latencias de búsqueda sí son fiables, con 80 mediciones y percentiles. Está prevista una entrega que repita las mediciones de tiempo para dar la media y la dispersión.

## Por qué cambia la recomendación

La entrega 7 recomendaba la búsqueda densa con Qdrant, OpenAI y la representación «completo». Descartaba la híbrida por lo que no cumplía: no veía los eventos, no aplicaba los filtros y las órdenes no la usaban. Esta entrega lo resuelve, y los datos deciden con el criterio de siempre: primero el contrato, después la calidad, la latencia y la operación.

1. **Contrato.** Los tres entornos ven los eventos y respetan los filtros. Ninguno queda descartado.
2. **Calidad.**
   - Con OpenAI · completo, la híbrida mejora a la densa: 0,650 o 0,662 frente a 0,625, una diferencia pequeña con 8 consultas.
   - La mejora es consistente: la híbrida integrada nunca queda por debajo de la densa, y en las otras configuraciones la supera con claridad.
   - Entre la híbrida de la aplicación y la integrada, la de la aplicación no gana con claridad en ninguna configuración: empatan con OpenAI · completo y la integrada gana en las otras tres.
3. **Latencia.** La integrada tarda lo mismo que la densa (35 ms frente a 36 ms). La de la aplicación tarda casi el doble y además necesita construir su índice al arrancar.
4. **Operación.** Con la integrada, Qdrant mantiene un único índice para todos los procesos: lo actualiza con cada escritura y no hay que reconstruirlo al arrancar.

Si Chroma hubiera sido el mejor motor en igualdad de código, la recomendación seguiría siendo Qdrant integrado, porque es la mejor opción disponible: Chroma local no ofrece la híbrida integrada (ver arriba). No hizo falta llegar a ese caso: con el mismo código, Chroma da la misma calidad y es más lento.

**Configuración recomendada desde esta entrega:** Qdrant, OpenAI `text-embedding-3-small`, representación «completo» y **búsqueda híbrida con el BM25 integrado en Qdrant**:
- `[busqueda] modo = "hibrida"`
- `[hibrido] bm25 = "motor"`
- `k_rrf = 60`

El proveedor y la representación no cambian. Con la híbrida integrada, las cuatro combinaciones quedan prácticamente empatadas (0,645–0,654), así que estos datos no dan motivo para cambiarlos. OpenAI · completo sigue siendo, además, la mejor búsqueda densa (0,625).

**La alternativa sin clave mejora mucho.** El modelo local con «título» pasa de 0,540 con la búsqueda densa a 0,654 con la híbrida integrada, al nivel de OpenAI. La recomendación sigue siendo OpenAI · completo, pero quien no pueda usar un proveedor externo ya no tiene que aceptar una calidad claramente menor.
