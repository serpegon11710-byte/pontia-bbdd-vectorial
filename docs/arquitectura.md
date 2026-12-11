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
6. **Motor** (entrega 5): las órdenes trabajan con la interfaz de `motores.py`, así que todo el flujo anterior se ejecuta igual en Qdrant o en Chroma (`--motor`). Los resultados de Chroma llevan el prefijo `chroma__` y nunca sustituyen a los oficiales. Detalle en [Chroma como segundo motor](08-chroma.md).
7. **Búsqueda híbrida** (entrega 6): la orden `hibrido` fusiona con RRF (`hibrido.py`) el ranking del motor y el de BM25 (`lexico.py`), y los compara por separado y fusionados. Es una evaluación: la búsqueda de la aplicación sigue siendo la densa. Detalle en [Búsqueda híbrida](09-busqueda-hibrida.md).
