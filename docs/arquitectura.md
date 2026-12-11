# Arquitectura

Diagrama del sistema de búsqueda semántica y control de catálogo de Aurum Market. GitHub lo muestra como imagen; en otros visores, el bloque `mermaid` se puede pegar en [mermaid.live](https://mermaid.live).

```mermaid
flowchart LR
    subgraph Datos["datos/ (no versionado)"]
        CAT["catalogo_productos.csv.gz<br/>15.000 productos"]
        CONS["consultas_*.csv<br/>relevancias_desarrollo.csv"]
        EVT["eventos_catalogo.csv"]
        ALT["altas_*.csv"]
    end

    subgraph Aurum["aurum/ (python -m aurum)"]
        DAT["datos.py<br/>limpieza, nulos,<br/>representaciones"]
        EMB["embeddings.py<br/>OpenAI o e5-small local"]
        ALM["almacen.py<br/>colecciones, upsert,<br/>espera de indexación"]
        BUS["busqueda.py<br/>ANN con filtro de marca<br/>y búsqueda exacta"]
        LEX["lexico.py<br/>baseline BM25"]
        MET["metricas.py<br/>nDCG, Recall, MRR"]
        ORD["ordenes.py<br/>ingestar, evaluar, eventos,<br/>duplicados, resultados"]
        MOT["motores.py<br/>interfaz común:<br/>MotorQdrant · MotorChroma"]
    end

    CACHE[("cache/embeddings/<br/>SQLite")]
    API["API de OpenAI<br/>text-embedding-3-small"]
    HF["Modelo local<br/>multilingual-e5-small (CPU)"]

    subgraph Docker["Docker"]
        QD[("Qdrant v1.20.3<br/>colecciones aurum__proveedor__representacion<br/>HNSW coseno, índices de payload")]
        CH[("Chroma 1.5.9<br/>mismas colecciones<br/>HNSW coseno, filtro where")]
    end

    RES["resultados/<br/>búsqueda, duplicados, métricas,<br/>experimentos/"]

    CAT --> DAT
    CONS --> ORD
    EVT --> ORD
    ALT --> ORD
    DAT --> EMB
    EMB <--> CACHE
    EMB -.->|"proveedor = openai"| API
    EMB -.->|"proveedor = local"| HF
    EMB --> ORD
    ORD -->|"--motor"| MOT
    MOT -->|"qdrant"| ALM
    MOT -->|"qdrant"| BUS
    ALM -->|"upsert por record_id"| QD
    BUS -->|"query_points + filtro"| QD
    MOT -->|"chroma: upsert, query + where<br/>(chromadb-client, HTTP)"| CH
    ORD --> LEX
    ORD --> MET
    LEX --> MET
    ORD --> RES
```

## Flujo

1. **Ingesta** (`ingestar`): `datos.py` construye el texto de cada producto según la representación (`titulo` o `completo`); `embeddings.py` lo codifica con el proveedor elegido, reutilizando la caché; `almacen.py` crea la colección e inserta los puntos con `record_id` como ID, y espera a que el índice HNSW esté completo antes de aceptar consultas.
2. **Búsqueda** (`buscar`, `evaluar`, `resultados`): la consulta se codifica con el mismo proveedor y se busca en Qdrant con el filtro de productos activos y, si se pide, de marca dentro de la propia consulta. La búsqueda exacta sirve de referencia para medir la fidelidad del ANN; BM25 sirve de baseline léxico.
3. **Mutaciones** (`eventos`): altas, actualizaciones y bajas se aplican con `upsert` y `delete` sobre el mismo `record_id`, y se verifica su visibilidad por ID y por búsqueda.
4. **Duplicados** (`duplicados`): cada alta se codifica y se compara con sus 5 vecinos más próximos; la regla calibrada en desarrollo decide si es duplicado y de qué producto.
5. **Resultados**: cada orden escribe en `resultados/<proveedor>__<representacion>/` y en `resultados/experimentos/`; la configuración final de `config.toml` publica además los ficheros oficiales en la raíz de `resultados/`.
6. **Motor**: las órdenes trabajan con la interfaz de `motores.py`, así que todo el flujo anterior se ejecuta igual en Qdrant o en Chroma (`--motor`). Los resultados de Chroma llevan el prefijo `chroma__` y nunca sustituyen a los oficiales ([Por motor](analisis/por-motor.md)).
7. **Búsqueda híbrida**: la orden `hibrido` fusiona con RRF (`hibrido.py`) el ranking del motor y el de BM25 (`lexico.py`), y los compara por separado y fusionados. Es una evaluación: la búsqueda de la aplicación sigue siendo la densa ([Por parámetro](analisis/por-parametro.md#búsqueda-híbrida)).

## Módulos y scripts

| Fichero | Responsabilidad |
|---|---|
| [`config.toml`](../config.toml) | Valores de la configuración ([parámetros](instalacion/README.md#parámetros-de-configuración)) |
| [`aurum/config.py`](../aurum/config.py) | Carga `config.toml`, `.env` y las variables `AURUM_*`; nombres de colección |
| [`aurum/datos.py`](../aurum/datos.py) | Lectura de los CSV, política de nulos (celda vacía → `None` → `null`), limpieza del HTML, representaciones y payload |
| [`aurum/embeddings.py`](../aurum/embeddings.py) | Proveedores OpenAI y local con una interfaz común y caché SQLite; errores de proveedor no disponible; rechaza textos vacíos |
| [`aurum/motores.py`](../aurum/motores.py) | Interfaz común de los motores (`MotorQdrant`, `MotorChroma`): crear, ingestar, esperar, contar, leer, upsert, borrar, buscar y limpiar |
| [`aurum/almacen.py`](../aurum/almacen.py) | Qdrant: colecciones (HNSW, índices de payload), ingesta por lotes con *upsert* por `record_id`, espera de indexación y limpieza (solo con confirmación y solo el prefijo de la actividad) |
| [`aurum/busqueda.py`](../aurum/busqueda.py) | Qdrant: búsqueda con filtro de marca y de productos activos dentro de la consulta; búsqueda exacta para medir la fidelidad del índice |
| [`aurum/lexico.py`](../aurum/lexico.py) | BM25 propio (`k1 = 1,5`, `b = 0,75`, sin acentos) |
| [`aurum/hibrido.py`](../aurum/hibrido.py) | Fusión RRF de rankings |
| [`aurum/metricas.py`](../aurum/metricas.py) | nDCG@10, Recall@10, MRR@10, fracción del top-10 con juicio y percentiles de latencia |
| [`aurum/ordenes.py`](../aurum/ordenes.py) | Las órdenes de `python -m aurum`; escriben `resultados/` |
| [`aurum/__main__.py`](../aurum/__main__.py) | Punto de entrada; traduce los errores previstos a un mensaje y al código de salida 2 |
| [`scripts/`](../scripts/) | `explorar_datos.py` (exploración inicial), `analizar_errores.py` (nDCG por consulta y top-10 con etiquetas), `medir_latencia.py` (latencia de los dos motores), `graficas_comparativa.py` y `grafica_hibrida.py` (gráficas), `generar_informe.py` (PDF del informe) |
| [`tests/`](../tests/) | Pruebas automáticas (`pytest`), también en GitHub Actions con cada motor; las de cada motor usan una colección temporal propia |

## Desarrollo

La bitácora de cada entrega (qué se hizo, en qué orden, qué falló y cómo se resolvió) está en [Desarrollo](desarrollo/README.md). Es un registro cronológico: lo vigente está en este documento y en el resto de `docs/`.
