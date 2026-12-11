# Conclusiones

## Configuración recomendada

| Elemento | Elección | Por qué |
|---|---|---|
| Base de datos vectorial | **Qdrant** v1.20.3, HNSW coseno (`m = 16`, `ef_construct = 128`, `ef` de búsqueda 128) | Misma calidad que Chroma, unas 7 veces más rápido, imagen casi 3 veces menor y estado del índice verificable ([Por motor](analisis/por-motor.md)) |
| Embeddings | **OpenAI `text-embedding-3-small`** | Mejor calidad en las tres métricas y única configuración densa que supera con claridad a BM25. La caché hace que cada texto se pague una sola vez ([Modelo local frente a cloud](analisis/local-vs-cloud.md)) |
| Representación | **`completo`**: título, marca, color, características y descripción, sin HTML | Con OpenAI mejora a `titulo` en nDCG (+0,045) y Recall ([Por parámetro](analisis/por-parametro.md#representación-textual)) |
| Búsqueda | **Densa**, con el filtro de marca y de productos activos dentro de la consulta | La única que cumple el contrato del sistema con los eventos y los filtros. La híbrida, que mide mejor, se adaptará en la entrega 8 ([más abajo](#la-búsqueda-híbrida-todavía-no)) |
| Duplicados | **Regla `score_lexico`**, umbral calibrado con las altas de desarrollo (0,7352 con los datos de la actividad) | F1 = 1,000 en desarrollo; no puede empeorar la decisión de duplicado ([Por parámetro](analisis/por-parametro.md#regla-de-duplicados)) |

Resultado en desarrollo: **nDCG@10 0,625, Recall@10 0,232 y MRR@10 0,875** ([tabla de resultados](analisis/README.md#calidad-de-la-búsqueda)). El índice no pierde nada frente a la búsqueda exacta, y la búsqueda tarda unos 32 ms (p50) con el vector de la consulta ya calculado.

## La búsqueda híbrida, todavía no

Fusionar el ranking denso con el de BM25 mide mejor en todas las configuraciones (0,662 con OpenAI · `completo`). No se recomienda todavía porque su BM25 se calcula en Python sobre el CSV inicial: no ve los eventos ni aplica los filtros de marca y de productos activos, y la aplicación no la usa al buscar ni al generar los resultados. El análisis completo está en [Por qué no se recomienda todavía](analisis/por-parametro.md#por-qué-no-se-recomienda-todavía).

Adaptarla está previsto en la [entrega 8](desarrollo/README.md#entregas): la búsqueda híbrida verá los eventos, aplicará los filtros y la usarán `buscar` y `resultados`. Entonces pasará a ser la configuración recomendada.

## Alternativa sin clave ni coste

El modelo local `multilingual-e5-small` con la representación `titulo`, para quien no pueda depender de un proveedor externo. Su calidad apenas supera a BM25 (nDCG 0,540) y su primera ingesta tarda unos 13 minutos en CPU. Se activa sin tocar `config.toml`, con `AURUM_PROVEEDOR=local` y `--representacion titulo` ([Instalación](instalacion/README.md#prioridad)).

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

[busqueda]
top_k = 10

[hibrido]
k_rrf = 60
barrido_k = [10, 30, 60, 100]
candidatos = 50

[duplicados]
regla = "score_lexico"
delta_lexico = 0.03
```

Una prueba automática comprueba, en GitHub Actions, que esta transcripción coincide con el `config.toml` del repositorio.

## Limitaciones

- **8 consultas de desarrollo** y juicios incompletos (entre el 52 % y el 61 % del top-10 tiene juicio): las métricas infravaloran a todos los sistemas, y una sola consulta mueve la media unas 0,04.
- **La regla léxica de duplicados** se apoya en un único caso de desarrollo.
- **La latencia** es la del motor, consultado desde Python por HTTP en el mismo equipo; no incluye codificar la consulta.
- **Todo se ejecutó en un único equipo** (i7-6700HQ, 16 GB): los tiempos describen esa ejecución.

## Qué cambiaría al crecer el catálogo

- **Índice y memoria.** Con millones de vectores, HNSW sí pierde precisión: habría que vigilar la fidelidad frente a la búsqueda exacta sobre una muestra fija y ajustar `ef` y `m`. Para contener la memoria (1.536 dimensiones × 4 bytes ≈ 6 KB por vector): cuantización, vectores en disco o un modelo de menor dimensión.
- **Ingesta.** Pasar de recargas completas a un flujo incremental de eventos, que ya es idempotente por `record_id`. Para cambiar de modelo, construir una colección nueva en paralelo y conmutar con un alias, sin cortar el servicio.
- **Coste de los embeddings.** Con millones de fichas, la caché por texto y los lotes pasan a ser imprescindibles, y un modelo local en GPU puede salir más barato que la API.
- **Evaluación.** Ampliar los juicios de relevancia (también para las altas nuevas) y recalibrar periódicamente el umbral de duplicados, porque la distribución de scores cambia con el catálogo.
