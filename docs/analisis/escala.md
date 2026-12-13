# Cómo crecen los tiempos con el catálogo

[Volver a Análisis y resultados](README.md)

La [optimización del BM25](optimizacion-bm25.md) se midió con 15.000 productos. La pregunta aquí: ¿qué pasa con los tiempos de la búsqueda híbrida con 1.500, 15.000 y 150.000?

## Método

- **Motores:** Qdrant, Chroma, OpenSearch y PostgreSQL, con OpenAI · `completo`, cada uno con los contenedores de los demás parados.
- **Tamaños:** 1.500 (uno de cada diez productos), 15.000 (el catálogo) y 150.000 (el catálogo y 9 copias con identificadores nuevos y el vector perturbado).
- **Los 150.000 son artificiales.** Sirven para medir tiempos y la fidelidad del índice, no la relevancia. Se miden con dos variantes del texto de las copias:
    - *texto repetido*: el vocabulario del BM25 no crece (86.534 palabras);
    - *vocabulario creciente*: se renombran palabras poco frecuentes hasta las 316.680 que predice la ley de Heaps ajustada sobre el catálogo (β = 0,56).
- **Variantes:** búsqueda densa; híbrida con el BM25 en la aplicación sin optimizar; la misma optimizada (índice incremental, búsquedas en paralelo y filtros precalculados); y las híbridas integradas de cada motor. Chroma en local no tiene.
- **Mediciones:** 24 consultas por 10 repeticiones, turnando el orden. Cada tiempo de arranque, 3 veces. Los tamaños pequeños, en dos pasadas completas.
- **Dos fases:** la híbrida optimizada se mide después de las demás, para no tener los dos índices en memoria. La densa, medida en las dos fases, difiere hasta un 16 %.
- **Fidelidad:** recall@10 frente a la búsqueda exacta, con 200 consultas artificiales, la mitad con filtro de marca.
- **Equipo:** 8 núcleos lógicos, 16 GB de memoria, de los que Docker tiene 7,7.

Script: [`medir_escala.py`](../../scripts/experimentos/medir_escala.py), lanzado con [`lanzar_escala.py`](../../scripts/experimentos/lanzar_escala.py). Resultados en `resultados/experimentos/escala.json`.

## Latencia

![Latencia mediana por motor y tamaño del catálogo](../img/escala_latencia.png)

Mediana en milisegundos. Con 1.500 y 15.000, media de las dos pasadas.

| Motor y búsqueda | 1.500 | 15.000 | 150.000, texto repetido | 150.000, vocabulario creciente |
|---|---|---|---|---|
| Qdrant · densa | 30 | 33 | 61 | 65 |
| Qdrant · aplicación sin optimizar | 41 | 68 | 338 | 335 |
| Qdrant · aplicación optimizada | 38 | 66 | 336 | 283 |
| Qdrant · integrada | 33 | 35 | 60 | 63 |
| Chroma · densa | 200 | 300 | 1.526 | 1.564 |
| Chroma · aplicación sin optimizar | 206 | 339 | 1.834 | 1.910 |
| Chroma · aplicación optimizada | 206 | 344 | 1.714 | 1.721 |
| OpenSearch · densa | 25 | 22 | 27 | 26 |
| OpenSearch · aplicación sin optimizar | 34 | 57 | 274 | 299 |
| OpenSearch · aplicación optimizada | 29 | 68 | 233 | 226 |
| OpenSearch · integrada | 38 | 35 | 48 | 55 |
| PostgreSQL · densa | 13 | 17 | 95 | 135 |
| PostgreSQL · aplicación sin optimizar | 16 | 44 | 363 | 427 |
| PostgreSQL · aplicación optimizada | 15 | 35 | 299 | 293 |
| PostgreSQL · integrada (pg_search) | 21 | 49 | 156 | 199 |
| PostgreSQL · integrada (tsvector) | 25 | 44 | 312 | 370 |

- **La híbrida integrada crece mucho menos que la de la aplicación.** Con diez veces más productos, la integrada de Qdrant pasa de 35 a 60 ms, y la de la aplicación, de 68 a 338 ms. El p95 de la aplicación a 150.000 ronda el segundo (1.060 ms, frente a 92 ms de la integrada).
- **Optimizar el BM25 en la aplicación no lo arregla.** A 150.000 recupera entre 2 y 189 ms. Sigue unas cinco veces por encima de la integrada en Qdrant y OpenSearch, y de 1,5 a 2 veces por encima de pg_search. Solo la variante `tsvector` de PostgreSQL es más lenta.
- **OpenSearch es el que menos crece.** A 150.000 tiene la densa (27 ms) y la integrada (48 ms) más rápidas.
- **En Chroma manda la búsqueda densa**, que se multiplica por cinco.
- **El vocabulario creciente cambia poco** frente a las diferencias anteriores. En PostgreSQL, la densa también sale más lenta (135 frente a 95 ms) aunque no usa el texto, así que esa diferencia no se puede atribuir al vocabulario.

### Con filtro de marca

Mediana en milisegundos a 150.000 productos con texto repetido, sin filtro y con él:

| Búsqueda | Sin filtro | Con filtro |
|---|---|---|
| Qdrant · integrada | 60 | 61 |
| Qdrant · aplicación sin optimizar | 442 | 271 |
| Chroma · densa | 1.556 | 676 |
| OpenSearch · integrada | 54 | 36 |
| PostgreSQL · integrada (pg_search) | 157 | 148 |
| PostgreSQL · integrada (tsvector) | 351 | 128 |

Filtrar por marca no encarece ninguna búsqueda de la tabla, y algunas salen claramente más baratas: hay menos candidatos que puntuar.

## Arranque, memoria y actualizaciones de la aplicación

| | 1.500 | 15.000 | 150.000 |
|---|---|---|---|
| Construir el índice BM25 | 0,5 a 0,8 s | 6 a 8 s | 64 a 81 s |
| Primera consulta de un proceso nuevo | 0,9 a 3,2 s | 8 a 12 s | 76 a 122 s |
| Cargar el índice guardado en disco | 0,1 s | 1,2 s | 12 a 14 s |
| Memoria del índice | 25 MB | 223 MB | 2,1 GB |
| Memoria máxima del proceso | 0,5 GB | 0,9 a 1 GB | 5,6 a 6,1 GB |
| Índice en disco | 5 MB | 51 MB | 0,5 GB |
| Actualizar un documento | menos de 1 ms | menos de 1 ms | menos de 1 ms |

Con 150.000 productos, cada proceso tarda más de un minuto en estar listo y ocupa varios gigabytes. Guardar el índice baja el arranque a unos 13 s, y actualizarlo por documento evita reconstruirlo. La búsqueda integrada no necesita nada de esto.

## Carga, memoria del motor y fidelidad

| Motor, 150.000 productos | Ingesta | Indexación | Memoria del contenedor |
|---|---|---|---|
| Qdrant | 8 min | 4 min | 1,4 GiB |
| Chroma | 9 a 10 min | incluida en la ingesta | 1,8 a 2,9 GiB |
| OpenSearch | 13 a 15 min | 6 a 8 min | 4,6 GiB |
| PostgreSQL | 6 a 7 min | 6 min | 3,1 a 3,2 GiB |

- **Fidelidad:** recall@10 de 1,000 en todos los casos, salvo OpenSearch con 15.000 (0,999). Con los parámetros de `config.toml`, el índice HNSW no pierde resultados en estos tamaños.
- **Mismo ranking:** la híbrida optimizada devuelve el mismo top-10 que la de la aplicación en las 24 consultas de las 24 mediciones.

## Decisión

No cambia la recomendación: **híbrida integrada en Qdrant**. Con diez veces más productos sigue en 60 ms y es la que menos memoria pide de las que tienen híbrida integrada. OpenSearch es la alternativa a revisar si el catálogo crece y la latencia pesa más que la memoria: a 150.000 es algo más rápido y ocupa unas tres veces más.

El BM25 en la aplicación solo tiene sentido con un catálogo del tamaño del de la actividad: a 150.000, en Qdrant multiplica por cinco la latencia y necesita gigabytes en cada proceso.

## Límites

- Los 150.000 productos son copias: los vecinos de cada vector son artificialmente parecidos y el texto apenas varía. No dicen nada sobre la calidad ni sobre la fidelidad de HNSW con millones de productos reales.
- Los tamaños grandes se midieron una sola vez. Entre dos pasadas de los tamaños pequeños, las medianas varían hasta un 21 %: las diferencias de ese orden no son concluyentes.
- La memoria libre del equipo antes de cada medición a 150.000 estaba entre 0,8 y 5,4 GB: el sistema puede haber recurrido al disco.
- El BM25 de la aplicación es una implementación propia en Python. Una biblioteca compilada sería más rápida; no se ha medido.
- El BM25 integrado de cada motor usa raíz de palabras y no devuelve el mismo ranking que el de la aplicación.
- No incluye codificar la consulta ni el coste de calcular los embeddings.
- Cada motor, con la configuración de `config.toml`: no se ha ajustado ninguno para el tamaño grande.
