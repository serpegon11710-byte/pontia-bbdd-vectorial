# Conclusiones

## Configuración recomendada

| Elemento | Elección | Por qué |
|---|---|---|
| Base de datos vectorial | **Qdrant** v1.20.3, HNSW coseno (`m = 16`, `ef_construct = 128`, `ef` de búsqueda 128) | Misma calidad que Chroma, unas 7 veces más rápido, imagen casi 3 veces menor y estado del índice verificable ([Por motor](analisis/por-motor.md)) |
| Embeddings | **OpenAI `text-embedding-3-small`** | Mejor calidad en las tres métricas y única configuración densa que supera con claridad a BM25. La caché hace que cada texto se pague una sola vez ([Modelo local frente a cloud](analisis/local-vs-cloud.md)) |
| Representación | **`completo`**: título, marca, color, características y descripción, sin HTML | Con OpenAI mejora a `titulo` en nDCG (+0,045) y Recall ([Por parámetro](analisis/por-parametro.md#representación-textual)) |
| Búsqueda | **Híbrida con el BM25 integrado en Qdrant**: vector y texto en una sola consulta, fusionados con RRF (`k = 60`), con el filtro de marca y de productos activos en las dos partes | Cumple el contrato con los eventos y los filtros, mejora a la densa en todas las configuraciones y tarda lo mismo que ella ([más abajo](#por-qué-la-búsqueda-híbrida-integrada)) |
| Reordenación | **Ninguna** (`[reordenacion] activa = false`) | Un cross-encoder mejora poco la búsqueda recomendada (nDCG +0,010 con el modelo ligero, +0,026 con el fuerte) y, en CPU, le añade 14 s y 145 s por consulta ([más abajo](#por-qué-sin-reordenación)) |
| Duplicados | **Regla `score_lexico`**, umbral calibrado con las altas de desarrollo (0,7352 con los datos de la actividad) | F1 = 1,000 en desarrollo; no puede empeorar la decisión de duplicado ([Por parámetro](analisis/por-parametro.md#regla-de-duplicados)) |

Resultado en desarrollo: **nDCG@10 0,650, Recall@10 0,250 y MRR@10 0,813** (la búsqueda densa sola: 0,625, 0,232 y 0,875) ([tabla de resultados](analisis/README.md#calidad-de-la-búsqueda)). La búsqueda tarda en torno a 35–40 ms (p50) con el vector de la consulta ya calculado, lo mismo que la densa medida en la misma ejecución.

## Por qué la búsqueda híbrida integrada

Se compararon tres formas de combinar el ranking denso con el de BM25 ([análisis completo](analisis/por-parametro.md#búsqueda-híbrida)):
- BM25 calculado en la aplicación, con Qdrant.
- BM25 calculado en la aplicación, con Chroma.
- BM25 integrado en Qdrant.

Las tres ven los eventos y respetan los filtros. Las razones para elegir la integrada:
- **Calidad.** Iguala o supera a la de la aplicación: empatan con OpenAI · `completo` (0,650 frente a 0,662, dentro del ruido de 8 consultas) y gana en las otras tres configuraciones. Su BM25 reduce las palabras a su raíz en español y encuentra más por sí solo.
- **Latencia.** Tarda lo mismo que la búsqueda densa (35 ms frente a 36 ms). La de la aplicación tarda casi el doble y necesita construir su índice BM25 cada vez que arranca un proceso. Optimizarla sin cambiar el ranking arregla sobre todo lo segundo: con el índice guardado en disco, el arranque baja de unos 9 s a 1,4 s, pero cada consulta solo baja de 75 a 65 ms, frente a los 34 ms de la integrada ([Optimización del BM25](analisis/optimizacion-bm25.md)).
- **Disponibilidad.** Chroma local no tiene búsqueda híbrida integrada ([Por motor](analisis/por-motor.md#búsqueda-híbrida-integrada-solo-en-qdrant)).

La búsqueda híbrida integrada pierde algo de MRR frente a la densa (0,813 frente a 0,875): en alguna consulta, el primer resultado relevante aparece más abajo. Gana en nDCG y en Recall, que miden el top-10 completo.

## Por qué sin reordenación

Se evaluó la reordenación de los 50 primeros candidatos con dos cross-encoders multilingües en CPU, `mmarco-mMiniLMv2-L12-H384-v1` (ligero) y `bge-reranker-v2-m3` (fuerte), sobre todas las búsquedas de Qdrant y de Chroma con la representación `completo` ([bitácora de la entrega 10](desarrollo/entrega-10-reordenacion.md)).

- **Mejora poco la búsqueda recomendada:** nDCG@10 de 0,650 a 0,660 con el ligero y a 0,676 con el fuerte, diferencias del orden de lo que mueve una sola consulta. El fuerte, además, baja el MRR@10 a 0,812.
- **Es muy lenta en CPU:** 14 s por consulta con el ligero y 145 s con el fuerte, frente a unos 35 ms de la búsqueda.
- **Ayuda mucho más cuando la búsqueda de partida es floja:** con los embeddings locales, la densa pasa de 0,526 a 0,660–0,686. Es la línea a estudiar si se quiere prescindir de OpenAI, con GPU o con menos candidatos.

Queda disponible para probarla: `buscar --reordenar`.

## Si hay que usar PostgreSQL

La recomendación de la actividad sigue siendo una base de datos vectorial. PostgreSQL con pgvector es una alternativa viable cuando pesa más usar un servicio gestionado o tener los vectores junto al resto de los datos ([Por motor](analisis/por-motor.md#postgresql)):

- Misma calidad densa, menos latencia que Qdrant en local y una híbrida integrada equivalente con pg_search o con `tsvector`.
- Con filtros que caigan sobre el índice HNSW hay que activar `hnsw.iterative_scan`: con su valor por defecto, una consulta filtrada puede volver vacía sin dar error ([detalle](analisis/por-motor.md#el-filtro-de-marca-en-postgresql)).
- Amazon RDS y Aurora ofrecen pgvector, pero pg_search no está en sus listas de extensiones. Nada se ha probado en AWS: es una propuesta a futuro, sin fecha.

## Si hay que usar OpenSearch

También es una alternativa viable, sobre todo si ya se usa Amazon OpenSearch Service para la búsqueda de texto ([Por motor](analisis/por-motor.md#opensearch)):

- Misma calidad densa, menos latencia que Qdrant en local, híbrida integrada en una sola petición y filtro de marca sin ajustes.
- Es el que más pesa: imagen de 2,88 GB y unos 3,2 GiB de memoria para 15.000 productos.
- Nada se ha probado en AWS: es una propuesta a futuro, sin fecha.

## Alternativa sin clave ni coste

El modelo local `multilingual-e5-small` con la representación `titulo`, para quien no pueda depender de un proveedor externo. Con la búsqueda híbrida integrada alcanza nDCG 0,654, al nivel de OpenAI; con la densa sola se queda en 0,540. Su primera ingesta tarda unos 13 minutos en CPU. Se activa sin tocar `config.toml`, con `AURUM_PROVEEDOR=local` y `--representacion titulo` ([Instalación](instalacion/README.md#prioridad)).

## Transcripción de `config.toml`

El `config.toml` de la configuración recomendada, que es el que trae el repositorio. Qué es cada parámetro: [Parámetros de configuración](instalacion/README.md#parámetros-de-configuración). Si se cambia el fichero, se ejecuta otra configuración; esta transcripción permite volver a la recomendada.

```toml
# Configuración de la ejecución. Qué es cada parámetro: docs/instalacion/README.md#parámetros-de-configuración
# Por qué estos valores (configuración recomendada): docs/conclusiones.md

[datos]
directorio = "datos"
catalogo_completo = "catalogo_productos.csv.gz"
catalogo_muestra = "catalogo_muestra.csv"

[embeddings]
proveedor = "openai"
modelo_openai = "text-embedding-3-small"
modelo_local = "intfloat/multilingual-e5-small"
lote = 128
cache = "cache/embeddings/embeddings.sqlite"

[representacion]
comparadas = ["titulo", "completo"]
final = "completo"

[motor]
por_defecto = "qdrant"

[qdrant]
url = "http://localhost:6333"
prefijo_coleccion = "aurum"
distancia = "Cosine"
hnsw_m = 16
hnsw_ef_construct = 128
hnsw_ef_busqueda = 128
indexing_threshold_kb = 100
lote_ingesta = 256
espera_indexacion_s = 300

[chroma]
url = "http://localhost:8000"
hnsw_m = 16
hnsw_ef_construct = 128
hnsw_ef_busqueda = 128
lote_ingesta = 256
espera_indexacion_s = 300

[postgres]
# Servidor local de docker-compose.yml (solo escucha en 127.0.0.1). Con Docker, POSTGRES_URL.
url = "postgresql://aurum:aurum@localhost:5432/aurum"
pg_search = true
hnsw_m = 16
hnsw_ef_construct = 128
hnsw_ef_busqueda = 128
iterative_scan = "strict_order"
lote_ingesta = 256

[opensearch]
# Servidor local de docker-compose.yml, sin seguridad y solo en 127.0.0.1. Con Docker, OPENSEARCH_URL.
url = "http://localhost:9200"
hnsw_m = 16
hnsw_ef_construct = 128
hnsw_ef_busqueda = 128
lote_ingesta = 256
espera_indexacion_s = 600

[busqueda]
top_k = 10
modo = "hibrida"

[hibrido]
bm25 = "motor"
idioma_motor = "spanish"
k_rrf = 60
barrido_k = [10, 30, 60, 100]
candidatos = 50

[reordenacion]
activa = false
modelo = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
comparados = ["cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", "BAAI/bge-reranker-v2-m3"]
candidatos = 50
barrido_candidatos = [10, 20, 50]
max_longitud = 512

[duplicados]
regla = "score_lexico"
delta_lexico = 0.03
```

Una prueba automática comprueba, en GitHub Actions, que esta transcripción coincide con el `config.toml` del repositorio.

## Limitaciones

- **8 consultas de desarrollo** y juicios incompletos (entre el 52 % y el 61 % del top-10 tiene juicio): las métricas infravaloran a todos los sistemas, y una sola consulta mueve la media unas 0,04.
- **La regla léxica de duplicados** se apoya en un único caso de desarrollo.
- **La latencia** es la del motor, consultado desde Python por HTTP en el mismo equipo; no incluye codificar la consulta. La de la reordenación es solo la del cross-encoder en CPU, sin GPU.
- **Todo se ejecutó en un único equipo** (i7-6700HQ, 16 GB): los tiempos describen esa ejecución.

## Qué cambiaría al crecer el catálogo

- **Latencia y arranque.** Medido hasta 150.000 productos ([Cómo crecen los tiempos](analisis/escala.md)): la híbrida integrada de Qdrant pasa de 35 a 60 ms y la de la aplicación, de 68 a 338 ms, con más de un minuto de arranque por proceso. El BM25 tiene que estar en el motor.
- **Índice y memoria.** Con millones de vectores, HNSW sí puede perder precisión: habría que vigilar la fidelidad frente a la búsqueda exacta sobre una muestra fija y ajustar `ef` y `m`. Para contener la memoria (1.536 dimensiones × 4 bytes ≈ 6 KB por vector): cuantización, vectores en disco o un modelo de menor dimensión.
- **Ingesta.** Pasar de recargas completas a un flujo incremental de eventos, que ya es idempotente por `record_id`. Para cambiar de modelo, construir una colección nueva en paralelo y conmutar con un alias, sin cortar el servicio.
- **Coste de los embeddings.** Con millones de fichas, la caché por texto y los lotes pasan a ser imprescindibles, y un modelo local en GPU puede salir más barato que la API.
- **Evaluación.** Ampliar los juicios de relevancia (también para las altas nuevas) y recalibrar periódicamente el umbral de duplicados, porque la distribución de scores cambia con el catálogo.
