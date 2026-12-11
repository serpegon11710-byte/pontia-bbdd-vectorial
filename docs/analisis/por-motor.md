# Análisis por motor: Qdrant y Chroma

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

`scripts/medir_latencia.py` mide los dos motores en la misma sesión: las 24 consultas, 20 repeticiones alternando qué motor va primero, los mismos vectores de consulta y 5 búsquedas de calentamiento por motor (480 mediciones por motor y configuración). Mide una llamada de búsqueda desde Python, sin calcular el vector de la consulta.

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
