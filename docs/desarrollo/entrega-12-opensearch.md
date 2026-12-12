# Entrega 12: OpenSearch como cuarto motor

## Por qué

La [entrega 11](entrega-11-postgresql.md) miró PostgreSQL como servicio gestionado. La otra opción habitual en AWS para vectores es Amazon OpenSearch Service. La pregunta de esta entrega: ¿qué se gana y qué se pierde con OpenSearch frente a los otros tres motores, con los mismos datos, vectores y consultas?

Las pruebas son solo en local, con Docker. No se ha probado nada en AWS: queda como propuesta a futuro, sin fecha.

## Qué se compara

OpenSearch 3.9.0 (imagen `opensearchproject/opensearch:3.9.0`), un nodo. Es la versión más reciente que Amazon OpenSearch Service lista como compatible ([versiones](https://docs.aws.amazon.com/opensearch-service/latest/developerguide/what-is.html), comprobado el 2026-12-12); el proyecto ya había publicado la 3.10. OpenSearch tiene licencia Apache 2.0.

| Búsqueda | Qué hace |
|---|---|
| Densa | Plugin k-NN, HNSW con el motor faiss, con los mismos `m`, `ef_construction` y `ef_search` que los demás |
| Híbrida · aplicación | El BM25 y la fusión RRF de la aplicación |
| Híbrida integrada | Consulta `hybrid` (BM25 y k-NN) con una tubería de búsqueda que fusiona con RRF, en una sola petición |

Que estas funciones estén disponibles en Amazon OpenSearch Service con la misma configuración no se ha comprobado.

## Cómo está hecho

- El código está en [`aurum/motor_opensearch.py`](../../aurum/motor_opensearch.py), con la misma interfaz que los demás motores y el cliente `opensearch-py`.
- Una colección es un índice de un fragmento y sin réplicas, para que un solo nodo lo deje en estado `green`.
- Texto: analizador propio con raíz en español y sin tildes, como en Qdrant y PostgreSQL.
- El filtro de marca y de productos activos va dentro de la consulta k-NN, y en las dos partes de la híbrida.
- El grafo HNSW se construye también en segmentos pequeños (`approximate_threshold = 0`).
- Tras la carga, los segmentos se unen en uno (`force merge`), lo recomendado para un índice k-NN recién cargado. Ese tiempo cuenta como indexación.
- `upsert` y `delete` van con `refresh=true`: vuelven cuando el cambio ya es visible.
- El servidor va sin el plugin de seguridad y solo escucha en `127.0.0.1`.

## Incidencias

| Síntoma | Causa | Solución |
|---|---|---|
| La búsqueda exacta daba puntuación 0 para un vector idéntico | El script `knn_score` puntúa en la misma escala que la k-NN, `(1 + similitud) / 2`, y el motor la convertía como `1 + similitud` | Misma conversión en las dos, y una prueba que compara las cinco puntuaciones con la similitud calculada aparte |

## El orden de duplicados y eventos

La [entrega 11](entrega-11-postgresql.md) afirmaba que PostgreSQL daba los mismos umbrales de duplicados que Qdrant y Chroma. No era así: con OpenAI · `completo` salía 0,7321 frente a 0,7352, y en local, 0,9123 frente a 0,9111. La causa no era el motor, sino el orden: con Qdrant y Chroma, `duplicados` se había ejecutado después de `eventos`, como indica la metodología; con PostgreSQL (y con OpenSearch al principio de esta entrega), antes, sobre el catálogo inicial. Las fichas que cambian los eventos son vecinas de algunas altas, y con ellas cambia el umbral.

Se repitieron `eventos`, `duplicados` y `resultados` en PostgreSQL y OpenSearch. Con el mismo orden, los cuatro motores dan los mismos umbrales (hasta la sexta cifra decimal) y las mismas 14 decisiones, con los dos modelos. Los resultados de `postgres__*` en el repositorio son los repetidos.

## El filtro de marca

Los mismos casos que en PostgreSQL (`scripts/experimentos/medir_filtro_opensearch.py`): cada consulta filtrada con su marca (propia) y con las marcas de las otras tres (ajena), top-10, con OpenAI · `completo`:

| Marca | Resultados | Como la exacta | Listas cortas | Latencia p50 |
|---|---|---|---|---|
| Propia (4 casos) | 40 de 40 | 40 | 0 | 18 ms |
| Ajena (12 casos) | 120 de 120 | 120 | 0 | 19 ms |

Con los vectores locales, lo mismo (40 de 40 y 120 de 120). A diferencia de pgvector, no hay un ajuste que activar: el filtro va dentro de la búsqueda y, según su documentación, el motor recurre a la búsqueda exacta sobre los filtrados si no reúne los resultados pedidos.

## Resultados

Calidad, latencia, ingesta y tamaños, frente a los otros tres motores: [comparación por motor](../analisis/por-motor.md#opensearch).

En los eventos del catálogo, las cuatro configuraciones ven las altas, los cambios y las bajas, y repetirlos no cambia nada. Los duplicados de desarrollo dan F1 1,000 con los dos modelos.
