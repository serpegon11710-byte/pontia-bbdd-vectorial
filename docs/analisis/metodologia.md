# Metodología

Protocolo común que se aplica, sin cambios, a cada configuración: motor, modelo de embeddings y representación textual. Las reglas están aquí, para que todas las comparaciones se hagan con los mismos criterios; los resultados, en [Análisis y resultados](README.md).

## 1. Configuraciones comparadas

El enunciado exige comparar al menos dos configuraciones relevantes. Con cada modelo se comparan **dos representaciones textuales**, que cambian una sola variable (qué texto se codifica):

| Representación | Texto codificado | Hipótesis |
|---|---|---|
| `titulo` | Título y marca | Poco ruido; puede quedarse corto en consultas descriptivas o por uso |
| `completo` | Campo `text` sin HTML: título, marca, color, características y descripción | Más contexto para consultas por intención; más ruido (listas de palabras clave, textos de vendedor) |

Ambas se comparan con el **baseline léxico BM25** sobre el mismo texto, para separar lo que aporta la representación densa de lo que aporta la simple coincidencia de palabras.

Parámetros fijos en todas las configuraciones: métrica coseno con vectores de norma 1, HNSW con `m=16`, `ef_construct=128` y `hnsw_ef=128`, y `top_k=10`.

**Motor.** El mismo protocolo se repite en una segunda base de datos vectorial, Chroma, con los mismos vectores (de la caché) y los mismos parámetros de HNSW. Con 2 motores, 2 proveedores y 2 representaciones resultan 8 configuraciones ([Por motor](por-motor.md)).

**Búsqueda híbrida.** Sobre las mismas 8 configuraciones, la orden `hibrido` compara BM25, denso y su fusión RRF en una misma ejecución ([Por parámetro](por-parametro.md#búsqueda-híbrida)). Donde este documento dice «Qdrant», en Chroma se aplica lo equivalente: el criterio de la prueba 1 es el recuento (Chroma no expone un estado de indexación) y el oráculo de la prueba 4 es una búsqueda exacta en Python (Chroma no tiene `exact=True`). La latencia de los dos motores se compara además en una medición conjunta, en la misma sesión (`scripts/experimentos/medir_latencia.py`).

## 2. Pruebas

Cada prueba se ejecuta con una orden de `python -m aurum`; los resultados detallados (configuración, métricas e IDs recuperados) se guardan en `resultados/experimentos/`.

| # | Prueba | Orden | Qué se mide | Criterio |
|---|---|---|---|---|
| 1 | Ingesta | `ingestar` | Tiempo de embeddings e ingesta, llamadas a la API, recuento y estado de indexación | Recuento = productos del catálogo, estado `green` y todos los vectores indexados |
| 2 | Idempotencia de la ingesta | `ingestar` dos veces | Recuento tras repetir | No aumenta |
| 3 | Calidad del ranking | `evaluar` | nDCG@10, Recall@10 y MRR@10 sobre las 8 consultas de desarrollo, frente a BM25 | Se elige la representación con mejor nDCG@10 |
| 4 | Fidelidad ANN | `evaluar` | Solapamiento del top-10 HNSW con el top-10 exacto (`exact=True`) en las 24 consultas | Separa la pérdida del índice del error del modelo |
| 5 | Latencia | `evaluar` | p50 y p95 de la búsqueda en Qdrant, con 5 consultas de calentamiento y 20 repeticiones de cada consulta | Describe esta ejecución; no compara proveedores |
| 6 | Filtros | `resultados` | Las 4 consultas filtradas por marca | Todos los resultados son de la marca pedida |
| 7 | Mutaciones | `eventos` | Recuento, lectura por ID y búsqueda tras los 24 eventos, y repetición | Estado esperado e idempotente; cada operación visible por ID y por búsqueda |
| 8 | Duplicados | `duplicados` | Precision, recall y F1 en desarrollo; falsos positivos y negativos | Umbral elegido solo con desarrollo |

## 3. Métricas de ranking

- **nDCG@10** con relevancia graduada ESCI: Exact = 3, Substitute = 2, Complement = 1, Irrelevant = 0.
- **Recall@10 y MRR@10**: se consideran relevantes **Exact y Substitute** (relevancia ≥ 2). Un sustituto satisface la necesidad de quien busca; un complemento, no. La elección no cambia entre experimentos.
- **Productos sin juicio**: cuentan como relevancia 0. Cada consulta tiene entre 16 y 40 juicios, así que un sistema puede recuperar productos útiles sin juicio y verse penalizado. Para hacerlo visible se registra la fracción del top-10 con juicio (`juzgados_en_top10`).

## 4. Detección de duplicados

- **Candidato:** el producto más próximo que devuelve Qdrant (top-1) para el texto de la nueva ficha, con la misma representación que la colección.
- **Regla:** duplicado si el score coseno del top-1 supera un umbral. Se comparan dos variantes para elegir *qué* producto se señala: `score` (siempre el top-1) y `score_lexico` (entre los candidatos que superan el umbral y están a menos de `delta_lexico` del primero, el de título más parecido por Jaccard de palabras). Las dos se calibran con desarrollo; la elegida se fija en `config.toml` y su justificación está en [Por parámetro](por-parametro.md#regla-de-duplicados).
- **Calibración:** el umbral se elige con `altas_desarrollo.csv` entre los puntos medios de los scores observados, maximizando F1; a igualdad, el más alto, para no bloquear altas legítimas. El conjunto de evaluación no se inspecciona.
- **Acierto:** una predicción positiva solo cuenta como verdadero positivo si el candidato es el `reference_product_id` correcto.

## 5. Orden de ejecución

Las pruebas se ejecutan en dos fases, sobre dos estados del catálogo:

| Fase | Estado del catálogo | Órdenes | Por qué |
|---|---|---|---|
| 1. Métricas de desarrollo | **Original** (la foto de `catalogo_productos.csv.gz`) | `ingestar --recrear` → `evaluar` | Los juicios de relevancia se hicieron sobre el catálogo original. Las altas de los eventos (`AURUM-NEW-*`) no tienen juicio: si estuvieran cargadas, ocuparían posiciones del top-10 y contarían como irrelevantes, de modo que las métricas medirían los eventos y no el sistema. Así, además, la comparación entre representaciones y modelos se hace siempre sobre la misma colección |
| 2. Sistema en producción | **Final** (con los eventos aplicados) | `eventos` → `duplicados` → `resultados` | El ranking ciego, los filtros y la detección de duplicados describen el sistema tal como queda tras las mutaciones, que es lo que usaría la tienda |

- **`--recrear` es necesario para volver al catálogo original.** Repetir `ingestar` sin él sobrescribe los productos modificados y repone los eliminados, pero no borra las altas de los eventos.
- **Sin coste adicional:** los embeddings salen de la caché, así que recrear la colección no vuelve a llamar a la API.
- **Para reproducir el estado final** tras una nueva ingesta hay que repetir `eventos`.
