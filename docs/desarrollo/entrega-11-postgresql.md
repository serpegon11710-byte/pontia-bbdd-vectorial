# Entrega 11: PostgreSQL como tercer motor (pgvector y pg_search)

## Por qué

PostgreSQL se puede contratar como servicio gestionado (por ejemplo, Amazon RDS y Aurora), lo que reduce el coste de mantener y desplegar una base de datos vectorial aparte. La pregunta de esta entrega: ¿qué se gana y qué se pierde al usarlo en lugar de Qdrant o Chroma, con los mismos datos, vectores y consultas?

Las pruebas son solo en local, con Docker. No se ha probado nada en AWS: queda como propuesta a futuro, sin fecha.

## Qué se compara

PostgreSQL 17.12 con pgvector 0.8.7 y pg_search 0.28.0 (imagen `paradedb/paradedb:0.28.0-pg17`). La versión 17 es una de las que ofrecen RDS y Aurora.

| Búsqueda | Qué hace | ¿Disponible en RDS y Aurora? |
|---|---|---|
| Densa | pgvector, índice HNSW con los mismos `m` y `ef_construction` que Qdrant y Chroma | Sí |
| Híbrida · aplicación | El BM25 y la fusión RRF de la aplicación | Sí |
| Híbrida integrada · pg_search | BM25 de ParadeDB, vector y RRF en una sola consulta SQL | No: pg_search no está en sus listas de extensiones |
| Híbrida integrada · `tsvector` | Búsqueda de texto de PostgreSQL (`ts_rank`, que no es BM25), vector y RRF en SQL | Sí |

La disponibilidad se comprobó el 2026-12-11 en las listas oficiales de extensiones de [RDS](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-extensions.html) y [Aurora](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraPostgreSQLReleaseNotes/AuroraPostgreSQL.Extensions.html). Las versiones de pgvector de esos servicios no tienen por qué coincidir con la probada. ParadeDB Community tiene licencia AGPL-3.0.

Con `[postgres] pg_search = false` el motor funciona sin pg_search, como lo haría en un servicio que no lo ofrece.

## Cómo está hecho

- Una colección es una tabla: los campos de la payload como columnas, el texto de la representación, el vector y una columna `tsvector` generada con una configuración de texto propia (raíz en español, sin tildes).
- Índices: HNSW del vector, B-tree de la marca, GIN del `tsvector` y BM25 de pg_search. Se crean después de la carga inicial.
- El filtro de marca y de productos activos va dentro de cada consulta, en las dos partes de la híbrida.
- Desempates: pg_search solo usa su recorrido de los mejores resultados si se ordena únicamente por la puntuación, así que `record_id` desempata después, fuera de la subconsulta.
- El servidor solo escucha en `127.0.0.1`, y la contraseña no aparece en los ficheros de resultados.

## Incidencias

| Síntoma | Causa | Solución |
|---|---|---|
| Una marca ausente se guardaba como el texto `NaN` | pandas marca las celdas vacías con `NaN`, un número | Se convierten en `NULL` antes de insertar |
| `could not resize shared memory segment` al crear el índice HNSW | Docker da 64 MB de memoria compartida a un contenedor; la construcción pedía unos 500 MB | `shm_size: 1g` en `docker-compose.yml` y en las pruebas automáticas |
| Con OpenAI · `completo`, la búsqueda densa tardaba 208 ms y el resto de configuraciones unos 16 ms | El vector (6 KB) se guardaba fuera de la fila; el planificador no contaba esa parte, veía la tabla pequeña y la recorría entera en lugar de usar el HNSW | `ALTER COLUMN embedding SET STORAGE PLAIN`. Con ello usa el índice y tarda 18 ms |

Ninguna de las dos últimas cambia la calidad de los resultados: solo se ven en el plan de la consulta, en la latencia o al construir el índice.

## El filtro de marca y el recorrido iterativo

pgvector filtra **después** de recorrer el índice HNSW. Con `hnsw.iterative_scan = off`, que es su valor por defecto, el recorrido entrega como mucho `hnsw.ef_search` candidatos (aquí 128): si pocos cumplen el filtro, la consulta devuelve menos resultados de los pedidos, o ninguno, **sin dar error**.

Se midió con `scripts/experimentos/medir_filtro_postgres.py`, con dos escenarios y dos tipos de caso:

- **Planificador:** la base tal como la usa la aplicación.
- **HNSW forzado:** sin el índice de marca y sin recorrido de la tabla, para que el filtro caiga sobre el HNSW. Representa un filtro sin índice propio, o poco selectivo.
- **Marca propia:** cada una de las 4 consultas filtradas con su marca.
- **Marca ajena:** cada consulta con las marcas de las otras tres (12 casos). El vector no tiene relación con el filtro.

Con los vectores de OpenAI · `completo`, top-10:

| Escenario | `iterative_scan` | Marca propia: resultados | Marca ajena: resultados | Marca ajena: listas vacías | Latencia p50 (propia / ajena) |
|---|---|---|---|---|---|
| Planificador | cualquiera | 40 de 40 | 120 de 120 | 0 | 15–19 / 16–17 ms |
| HNSW forzado | `off` | 29 de 40 | **3 de 120** | **11 de 12** | 19 / 20 ms |
| HNSW forzado | `strict_order` | 40 de 40 | 120 de 120 (110 como la exacta) | 0 | 21 / 79 ms |
| HNSW forzado | `relaxed_order` | 40 de 40 | 120 de 120 (119 como la exacta) | 0 | 20 / 69 ms |

Con los vectores locales el resultado es equivalente: con `off`, 28 de 40 con la marca propia y 4 de 120 con la ajena.

- **Con el índice de marca, PostgreSQL no usa el HNSW:** lee las filas de la marca (entre 30 y 295 en estas consultas) y las ordena. Es una búsqueda exacta, y por eso el modo no influye.
- **El problema aparece cuando el filtro cae sobre el HNSW.** La aplicación usa `strict_order` para que no ocurra.

Una primera versión de la medición daba los tres modos iguales porque el plan nunca pasaba por el HNSW. Desde entonces el script anota el plan de cada caso.

## Resultados

Calidad, latencia, ingesta y tamaños, frente a Qdrant y Chroma: [comparación por motor](../analisis/por-motor.md).

En los eventos del catálogo, las cuatro configuraciones de PostgreSQL ven las altas, los cambios y las bajas, y repetirlos no cambia nada. Los duplicados de desarrollo dan F1 1,000 con los dos modelos, con los mismos umbrales que Qdrant y Chroma. (Cuando se publicó esta entrega no era así: `duplicados` se había ejecutado antes que `eventos`. Se repitió en la [entrega 12](entrega-12-opensearch.md#el-orden-de-duplicados-y-eventos), y con ese orden coinciden.)
