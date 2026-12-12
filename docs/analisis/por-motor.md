# Análisis por motor: Qdrant, Chroma, PostgreSQL y OpenSearch

Primero se comparan las dos bases de datos vectoriales, Qdrant y Chroma. [PostgreSQL con pgvector](#postgresql) se añadió después (entrega 11) y [OpenSearch](#opensearch), en la entrega 12, con los mismos datos y vectores.

## Qdrant y Chroma

Se compararon dos bases de datos vectoriales con **los mismos vectores** (de la caché de embeddings) y **los mismos parámetros de HNSW** (`m = 16`, `ef_construct = 128`, `ef` de búsqueda 128, métrica coseno). Así, las diferencias de calidad solo pueden venir del índice o de cómo cada motor aplica los filtros, y las de tiempo, del motor y de su cliente.

| Motor | Versión | Instalación |
|---|---|---|
| Qdrant | v1.20.3, SDK `qdrant-client` | [Instalar Qdrant](../instalacion/qdrant.md) |
| Chroma | 1.5.9, cliente HTTP `chromadb-client` | [Instalar Chroma](../instalacion/chroma.md) |

Los dos corren como servidor en Docker y se consultan por HTTP desde el mismo equipo. La aplicación no sabe qué motor usa: las órdenes trabajan con una interfaz común (`aurum/motores.py`), así que el protocolo es el mismo código en los dos.

## Cómo se adaptó Chroma

Algunas operaciones de Qdrant no tienen equivalente directo en Chroma:

| Aspecto | Qdrant | Chroma |
|---|---|---|
| Score | Similitud coseno | Devuelve una distancia; se convierte a `1 − distancia` para que los umbrales de duplicados sean comparables |
| Valores ausentes | `null` en la payload | Chroma no admite nulos en los metadatos: no se guardan, y al leer vuelven como `None` |
| Filtro de marca y de activos | Condición de payload dentro de la consulta | Filtro `where` dentro de la consulta |
| Búsqueda exacta (oráculo de fidelidad) | `exact=True` | Similitud coseno en Python sobre todos los vectores de la colección, con el mismo filtro |
| Espera tras la ingesta | Estado `green` y todos los vectores indexados | Hasta que el recuento coincide (no expone un estado de indexación) |

## Calidad

Idéntica: nDCG@10, Recall@10 y MRR@10 coinciden en los dos motores en las 4 combinaciones de proveedor y representación ([tabla de resultados](README.md#calidad-de-la-búsqueda)).

| Proveedor | Representación | Fidelidad Qdrant | Fidelidad Chroma |
|---|---|---|---|
| OpenAI | `titulo` | 1,000 | 1,000 |
| OpenAI | `completo` | 1,000 | 1,000 |
| local | `titulo` | 1,000 | 1,000 |
| local | `completo` | 1,000 | 0,996 |

La fidelidad es el solape medio del top-10 del HNSW con el de la búsqueda exacta, en las 24 consultas. La única diferencia, en Chroma con local · `completo`, no cambia las métricas de calidad.

En la búsqueda híbrida con el BM25 en la aplicación, que es el mismo código en los dos motores, la calidad es casi la misma:

| Configuración | Qdrant | Chroma |
|---|---|---|
| OpenAI · `titulo` | 0,625 | 0,619 |
| OpenAI · `completo` | 0,662 | 0,662 |
| local · `titulo` | 0,633 | 0,645 |
| local · `completo` | 0,585 | 0,589 |

Como el top-10 denso coincide, las diferencias solo pueden venir de los candidatos densos entre las posiciones 11 y 50, que también entran en la fusión.

## Latencia

`scripts/experimentos/medir_latencia.py` mide los dos motores en la misma sesión: las 24 consultas, 20 repeticiones alternando qué motor va primero, los mismos vectores de consulta y 5 búsquedas de calentamiento por motor (480 mediciones por motor y configuración). Mide una llamada de búsqueda desde Python, sin calcular el vector de la consulta.

| Proveedor | Representación | Qdrant p50 | Qdrant p95 | Chroma p50 | Chroma p95 |
|---|---|---|---|---|---|
| OpenAI | `titulo` | 34,0 ms | 55,6 ms | 246,6 ms | 384,3 ms |
| OpenAI | `completo` | 31,8 ms | 54,9 ms | 239,3 ms | 347,1 ms |
| local | `titulo` | 30,1 ms | 50,7 ms | 236,4 ms | 347,8 ms |
| local | `completo` | 31,7 ms | 51,2 ms | 241,1 ms | 389,1 ms |

![Latencia de la búsqueda por configuración y motor](../img/comparativa_latencia.png)

Chroma tarda unas 7 veces más que Qdrant en todas las configuraciones. La latencia apenas depende de la dimensión del vector (1.536 con OpenAI, 384 con el modelo local).

En la búsqueda híbrida (50 candidatos de cada ranking y fusión RRF), la mediana por consulta es:
- **BM25 en la aplicación:** de 45 a 104 ms en Qdrant y de 291 a 340 ms en Chroma. La diferencia es la de la búsqueda en el motor.
- **BM25 integrado en Qdrant:** de 33 a 40 ms, lo mismo que la búsqueda densa.

Detalle en [Por parámetro](por-parametro.md#dónde-se-calcula-el-bm25).

## Eventos, filtros y duplicados

No hay diferencias entre los dos motores:
- Los 24 eventos aplicados dos veces dejan el recuento en 15.000, sin fallos de visibilidad, tanto en la búsqueda densa como en las híbridas.
- Las 4 consultas filtradas devuelven 10 resultados de la marca pedida con todas las búsquedas.
- La calibración de duplicados lleva a los mismos umbrales (iguales hasta la sexta cifra decimal) y a las mismas decisiones.

## Operación

| Aspecto | Qdrant | Chroma |
|---|---|---|
| Imagen del servidor | 286 MB | 826 MB |
| Estado de indexación | Expuesto (`green`, vectores indexados) | No expuesto |
| Búsqueda exacta integrada | Sí | No |
| BM25 y búsqueda híbrida integrados | Sí: índice de texto con puntuación BM25 y fusión RRF en una sola consulta | No en local ([ver abajo](#búsqueda-híbrida-integrada-solo-en-qdrant)) |

### Búsqueda híbrida integrada: solo en Qdrant

Comprobado en los dos servidores del proyecto:

- **Qdrant v1.20.3** puntúa con BM25 un campo de texto de la payload (índice de texto con `scoring`, [documentación](https://qdrant.tech/documentation/search/text-search/full-text-search/)) y lo combina con el vector en una sola consulta: dos `prefetch`, cada uno con el filtro de marca y de activos, fusionados con RRF. Calcula la longitud media de los documentos a partir de los datos, admite raíz de palabras en español y ve las actualizaciones y los borrados en cuanto se confirman.
- **Chroma 1.5.9 en local** rechaza el índice disperso («Sparse vector indexing is not enabled in local») y la API `Search` que hace la fusión («Search operation is not implemented for local executor»). Las dos funciones solo existen en Chroma Cloud ([documentación](https://docs.trychroma.com/cloud/schema/sparse-vector-search)). Que la API `Search` funcione en el Chroma de un solo nodo es una petición abierta desde marzo de 2026 ([#6716](https://github.com/chroma-core/chroma/issues/6716)), sin respuesta del equipo de Chroma a fecha de esta entrega. Una propuesta externa para cubrir una parte, solo la búsqueda dispersa exacta, sin BM25 ni fusión ([#7949](https://github.com/chroma-core/chroma/pull/7949)), se cerró sin aceptarse.

Por eso, en Chroma la búsqueda híbrida solo puede hacerse con el BM25 y la fusión en la aplicación.

## Resultado

Con los mismos vectores y el mismo índice, los dos motores dan la misma calidad, aplican igual los filtros y los eventos, y llevan a las mismas decisiones de duplicados. Qdrant tiene cuatro ventajas:
- **Es unas 7 veces más rápido.**
- Su imagen es casi 3 veces menor.
- Expone el estado del índice, lo que permite verificar la ingesta antes de aceptar consultas.
- Es el único que integra la búsqueda híbrida, con la latencia de la densa.

Es el motor de la configuración recomendada.

## PostgreSQL

PostgreSQL 17.12 con pgvector 0.8.7 y pg_search 0.28.0, en Docker ([Instalar PostgreSQL](../instalacion/postgres.md)). Mismos vectores, mismos parámetros de HNSW y mismo protocolo. Se prueba porque existe como servicio gestionado; qué funciona en cada caso está en la [bitácora de la entrega 11](../desarrollo/entrega-11-postgresql.md#qué-se-compara). Nada se ha probado fuera del equipo local.

La configuración recomendada no cambia: es la de la actividad, con bases de datos vectoriales.

### Calidad

La búsqueda densa es idéntica a la de Qdrant y Chroma: nDCG@10 0,580 y 0,625 con OpenAI (`titulo` y `completo`), 0,540 y 0,526 con el modelo local. Fidelidad del HNSW: 1,000 salvo en local · `completo` (0,996).

| Configuración (nDCG@10) | Híbrida · aplicación | Integrada · pg_search | Integrada · `tsvector` | Integrada en Qdrant | Solo pg_search | Solo `tsvector` |
|---|---|---|---|---|---|---|
| OpenAI · `titulo` | 0,619 | 0,649 | 0,647 | 0,648 | 0,653 | 0,631 |
| OpenAI · `completo` | 0,662 | 0,645 | 0,645 | 0,650 | 0,639 | 0,563 |
| local · `titulo` | 0,645 | 0,660 | 0,654 | 0,654 | 0,653 | 0,631 |
| local · `completo` | 0,589 | 0,626 | 0,613 | 0,645 | 0,639 | 0,563 |

- Las dos integradas quedan cerca de la de Qdrant. Las diferencias son del orden de lo que mueve una sola consulta.
- **Sola, la búsqueda de texto de PostgreSQL es peor que BM25 con textos largos** (0,563 frente a 0,639 en `completo`): `ts_rank` no pondera como BM25. Al fusionarla con los vectores, la diferencia casi desaparece.
- La híbrida de la aplicación usa el mismo BM25 en Python que en los otros motores, y da los mismos valores que con Chroma.

### Latencia

Los tres motores, medidos en la misma sesión y alternando el orden (`scripts/experimentos/medir_latencia.py`, `resultados/experimentos/latencia_motores__postgres.json`). Búsqueda densa top-10, p50 / p95:

| Proveedor · representación | Qdrant | Chroma | PostgreSQL |
|---|---|---|---|
| OpenAI · `titulo` | 33 / 59 ms | 305 / 470 ms | 19 / 35 ms |
| OpenAI · `completo` | 33 / 62 ms | 293 / 426 ms | 18 / 33 ms |
| local · `titulo` | 32 / 55 ms | 314 / 479 ms | 18 / 33 ms |
| local · `completo` | 34 / 52 ms | 336 / 537 ms | 19 / 40 ms |

PostgreSQL responde en algo más de la mitad del tiempo que Qdrant. La medida incluye el cliente: Qdrant y Chroma se consultan por HTTP y PostgreSQL por su protocolo binario. Las cifras de esta sesión no se mezclan con las de [la medición anterior](#latencia), hecha solo con los dos primeros.

La híbrida tarda en PostgreSQL, por consulta (p50): 23–34 ms con el BM25 en la aplicación, 44–54 ms con pg_search y 24–44 ms con `tsvector`.

### El filtro de marca en PostgreSQL

pgvector aplica el filtro **después** de recorrer el índice HNSW. Con `hnsw.iterative_scan = off`, su valor por defecto, una consulta filtrada que pase por el índice puede devolver **menos resultados de los pedidos, o ninguno, sin dar error**. Con los vectores de OpenAI, top-10, forzando el uso del HNSW:

| `iterative_scan` | Consultas con su marca (4) | Consultas con otra marca (12) |
|---|---|---|
| `off` | 29 de 40 resultados | 3 de 120; 11 listas vacías |
| `strict_order` (el usado) | 40 de 40 | 120 de 120 |
| `relaxed_order` | 40 de 40 | 120 de 120 |

Con el índice B-tree de la marca, el planificador no usa el HNSW para estas consultas: lee los productos de la marca y hace una búsqueda exacta, y los tres modos aciertan todo. Detalle y método en la [bitácora](../desarrollo/entrega-11-postgresql.md#el-filtro-de-marca-y-el-recorrido-iterativo).

### Ingesta, tamaño y operación

Ingesta desde cero con la caché llena, media de 5 repeticiones, en segundos, para `titulo` / `completo`:

| Motor · modelo | Escritura | Indexación |
|---|---|---|
| Qdrant · OpenAI | 57 / 65 | 9 / 13 |
| Chroma · OpenAI | 69 / 87 | 0,1 / 0,2 (no la expone) |
| PostgreSQL · OpenAI | 35 / 46 | 20 / 21 |
| Qdrant · local | 14 / 34 | 9 / 14 |
| Chroma · local | 54 / 72 | 0,1 / 0,2 (no la expone) |
| PostgreSQL · local | 13 / 20 | 11 / 14 |

Qdrant y Chroma se midieron en la [entrega 9](../desarrollo/entrega-09-mediciones-de-tiempo.md) y PostgreSQL en otra sesión, en la que además leer los vectores de la caché (que no depende del motor) fue mucho más lento. Las diferencias pequeñas entre sesiones no son concluyentes.

| Aspecto | PostgreSQL |
|---|---|
| Imagen del servidor | 1,59 GB (Qdrant 286 MB, Chroma 826 MB); incluye PostgreSQL, pgvector, pg_search y otras extensiones |
| Índice HNSW de 15.000 productos | 117 MB con 1.536 dimensiones; 29 MB con 384 |
| Tabla con sus índices | 255–293 MB con OpenAI; 72–112 MB en local |
| Índice de pg_search / GIN de `tsvector` (`completo`) | 11 MB / 10 MB |
| Estado de indexación | `CREATE INDEX` vuelve cuando el índice está completo |
| Búsqueda exacta integrada | Sí, desactivando el recorrido de índices en la consulta |

Dos ajustes imprescindibles, que no se notan en la calidad:
- **Los vectores, dentro de la fila** (`SET STORAGE PLAIN`). Si no, con 1.536 dimensiones el planificador no usa el HNSW y la búsqueda densa pasa de 18 a 208 ms.
- **Memoria compartida para construir el HNSW** (`shm_size: 1g` en Docker).

## OpenSearch

OpenSearch 3.9.0 con los plugins k-NN (HNSW de faiss) y neural-search, un nodo en Docker ([Instalar OpenSearch](../instalacion/opensearch.md)). Mismos vectores, mismos parámetros de HNSW y mismo protocolo. Se prueba porque es la otra opción gestionada habitual en AWS (Amazon OpenSearch Service); ver la [bitácora de la entrega 12](../desarrollo/entrega-12-opensearch.md). Nada se ha probado fuera del equipo local.

La configuración recomendada no cambia.

### Calidad

La búsqueda densa es idéntica a la de los otros tres motores: nDCG@10 0,580 y 0,625 con OpenAI (`titulo` y `completo`), 0,540 y 0,526 con el modelo local. Fidelidad del HNSW: 1,000 salvo en local · `completo` (0,996).

| Configuración (nDCG@10) | Híbrida · aplicación | Integrada en OpenSearch | Integrada en Qdrant | Solo BM25 de OpenSearch |
|---|---|---|---|---|
| OpenAI · `titulo` | 0,619 | 0,637 | 0,648 | 0,647 |
| OpenAI · `completo` | 0,662 | 0,651 | 0,650 | 0,624 |
| local · `titulo` | 0,633 | 0,666 | 0,654 | 0,647 |
| local · `completo` | 0,581 | 0,619 | 0,645 | 0,624 |

- La integrada queda cerca de la de Qdrant en las cuatro configuraciones.
- El BM25 de OpenSearch con raíz en español queda al nivel del de Qdrant (0,656 y 0,636).
- La híbrida de la aplicación usa el mismo BM25 en Python que en los otros motores.

### Latencia

Los cuatro motores, medidos en la misma sesión y alternando el orden (`scripts/experimentos/medir_latencia.py`, `resultados/experimentos/latencia_motores__opensearch.json`). Búsqueda densa top-10, p50 / p95:

| Proveedor · representación | Qdrant | Chroma | PostgreSQL | OpenSearch |
|---|---|---|---|---|
| OpenAI · `titulo` | 37 / 73 ms | 271 / 392 ms | 17 / 37 ms | 20 / 28 ms |
| OpenAI · `completo` | 35 / 70 ms | 294 / 427 ms | 18 / 40 ms | 21 / 30 ms |
| local · `titulo` | 31 / 53 ms | 288 / 435 ms | 17 / 32 ms | 18 / 25 ms |
| local · `completo` | 32 / 59 ms | 285 / 428 ms | 16 / 31 ms | 19 / 29 ms |

OpenSearch queda cerca de PostgreSQL y por debajo de Qdrant, y es el que menos se dispersa (p95). La medida incluye el cliente. Las cifras de esta sesión no se mezclan con las de las anteriores.

La híbrida tarda en OpenSearch, por consulta (p50): 29–47 ms con el BM25 en la aplicación y 23–48 ms integrada.

### Filtros, eventos y duplicados

- **Filtro de marca:** va dentro de la consulta k-NN. En los 16 casos (marca propia y ajena) devuelve los 10 resultados pedidos, los mismos que la búsqueda exacta, sin ningún ajuste ([detalle](../desarrollo/entrega-12-opensearch.md#el-filtro-de-marca)).
- **Eventos:** las cuatro configuraciones ven altas, cambios y bajas, y repetirlos no cambia nada.
- **Duplicados:** con la representación `completo`, F1 1,000 en desarrollo, los mismos umbrales que en los otros tres motores (iguales hasta la sexta cifra decimal) y las mismas 14 decisiones de evaluación, con los dos modelos.

### Ingesta, tamaño y operación

Ingesta desde cero con la caché llena, media de 5 repeticiones, en segundos, para `titulo` / `completo`:

| Motor · modelo | Escritura | Indexación |
|---|---|---|
| OpenSearch · OpenAI | 80 / 78 | 23 / 19 |
| OpenSearch · local | 23 / 28 | 12 / 13 |

La indexación incluye el `force merge` que une los segmentos en uno. Los demás motores están en [la tabla de PostgreSQL](#ingesta-tamaño-y-operación); son sesiones distintas y las diferencias pequeñas no son concluyentes.

| Aspecto | OpenSearch |
|---|---|
| Imagen del servidor | 2,88 GB (unos 1,16 GB comprimida); es la mayor de las cuatro |
| Memoria del contenedor | Unos 3,2 GiB, con 2 GB de montón reservados |
| Índice de 15.000 productos | 182–197 MB con OpenAI; 50–65 MB en local |
| Arranque | Unos 90 s |
| Estado de indexación | Salud del índice (`green`) y recuento |
| Búsqueda exacta integrada | Sí (`script_score`) |
