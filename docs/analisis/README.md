# Análisis y resultados

Qué se comparó, con qué método y qué salió. Los números de calidad están en una sola tabla, la de este documento; los documentos de cada bloque la comentan y añaden sus propias mediciones.

| Documento | Contenido |
|---|---|
| [Metodología](metodologia.md) | Configuraciones comparadas, pruebas, métricas, calibración de duplicados y orden de ejecución |
| [Por motor](por-motor.md) | Qdrant, Chroma, PostgreSQL y OpenSearch: calidad, fidelidad del índice, latencia, eventos y filtros |
| [Por parámetro](por-parametro.md) | Representación textual, regla de duplicados y búsqueda híbrida (dónde calcular el BM25) |
| [Modelo local frente a cloud](local-vs-cloud.md) | `multilingual-e5-small` en CPU frente a OpenAI `text-embedding-3-small` |
| [Optimización del BM25](optimizacion-bm25.md) | Cuánto se puede acelerar la búsqueda híbrida con el BM25 en la aplicación, sin cambiar el ranking |
| [Cómo crecen los tiempos](escala.md) | La latencia, el arranque y la memoria con 1.500, 15.000 y 150.000 productos |
| [Experimentos](experimentos.md) | Los scripts de medición: qué pregunta responde cada uno, cómo se ejecuta y qué escribe |
| [Conclusiones](../conclusiones.md) | La configuración recomendada y su `config.toml` |

## Resultados

### Calidad de la búsqueda

8 consultas de desarrollo, catálogo inicial, relevancia ESCI (para Recall y MRR cuentan como relevantes Exact y Substitute; ver [Metodología](metodologia.md#3-métricas-de-ranking)).

| Proveedor | Representación | Sistema | nDCG@10 | Recall@10 | MRR@10 | Top-10 con juicio |
|---|---|---|---|---|---|---|
| — | `titulo` | BM25 | 0,530 | 0,196 | 0,828 | 52 % |
| — | `completo` | BM25 | 0,552 | 0,187 | 0,750 | 61 % |
| — | `titulo` | BM25 de Qdrant | 0,656 | 0,255 | 0,938 | 66 % |
| — | `completo` | BM25 de Qdrant | 0,636 | 0,246 | 0,875 | 65 % |
| local | `titulo` | Denso | 0,540 | 0,199 | 0,646 | 59 % |
| local | `titulo` | Híbrido · aplicación | 0,633 | 0,251 | 0,830 | 65 % |
| local | `titulo` | Híbrido · integrado | 0,654 | 0,255 | 0,900 | 65 % |
| local | `completo` | Denso | 0,526 | 0,207 | 0,719 | 54 % |
| local | `completo` | Híbrido · aplicación | 0,585 | 0,232 | 0,781 | 60 % |
| local | `completo` | Híbrido · integrado | 0,645 | 0,250 | 0,813 | 65 % |
| OpenAI | `titulo` | Denso | 0,580 | 0,199 | 0,875 | 58 % |
| OpenAI | `titulo` | Híbrido · aplicación | 0,625 | 0,242 | 0,889 | 63 % |
| OpenAI | `titulo` | Híbrido · integrado | 0,648 | 0,248 | 0,906 | 65 % |
| OpenAI | `completo` | Denso | 0,625 | 0,232 | 0,875 | 61 % |
| OpenAI | `completo` | Híbrido · aplicación | 0,662 | 0,253 | 0,875 | 66 % |
| **OpenAI** | **`completo`** | **Híbrido · integrado** | **0,650** | **0,250** | **0,813** | 64 % |

- **Qué es cada sistema:**
  - **Denso:** el vecino más próximo en la base de datos vectorial.
  - **BM25** (el de la aplicación) y **BM25 de Qdrant:** solo texto. El de Qdrant reduce las palabras a su raíz en español.
  - **Híbrido:** fusiona con RRF el ranking denso y el de BM25 (`k = 60`, 50 candidatos de cada uno). En el **híbrido · aplicación**, el BM25 y la fusión se calculan en Python; en el **híbrido · integrado**, los hace Qdrant en una sola consulta. Comparación completa: [Por parámetro](por-parametro.md#búsqueda-híbrida).
- **Los dos motores dan la misma calidad.** Denso y BM25 son idénticos en Qdrant y en Chroma, en las 4 combinaciones. El híbrido de la aplicación difiere como mucho en 0,012 ([Por motor](por-motor.md#calidad)). Chroma no tiene híbrido integrado. PostgreSQL, añadido después, da la misma calidad densa; sus tablas están en [Por motor](por-motor.md#postgresql). Lo mismo con [OpenSearch](por-motor.md#opensearch).
- **En negrita, la configuración recomendada** ([Conclusiones](../conclusiones.md)). Con 8 consultas empata con el híbrido de la aplicación y tarda lo mismo que el denso.
- **«Top-10 con juicio»** es la fracción de los resultados que tiene juicio de relevancia. El resto cuenta como irrelevante, así que las métricas son una cota inferior.
- **Con 8 consultas, una sola mueve la media unas 0,04:** las diferencias pequeñas no son concluyentes.

![nDCG@10 por configuración y motor](../img/comparativa_ndcg.png)

![nDCG@10 de la búsqueda híbrida en los tres entornos, con la densa como referencia](../img/comparativa_hibrida.png)

![Latencia de la búsqueda híbrida en los tres entornos](../img/latencia_hibrida.png)

### Detección de duplicados

Regla `score_lexico`, umbral calibrado solo con las 14 altas de desarrollo. Idéntico en los cuatro motores con `completo`, con las órdenes en el mismo orden (`eventos` antes que `duplicados`).

| Proveedor | Representación | Umbral | F1 (desarrollo) | Evaluación: marcadas como duplicado |
|---|---|---|---|---|
| local | `titulo` | 0,9431 | 1,000 | 1 de 14 |
| local | `completo` | 0,9111 | 1,000 | 2 de 14 |
| OpenAI | `titulo` | 0,8095 | 0,857 | 2 de 14 |
| **OpenAI** | **`completo`** | **0,7352** | **1,000** | **2 de 14** |

La comparación entre las reglas `score` y `score_lexico` está en [Por parámetro](por-parametro.md#regla-de-duplicados).

### Pruebas funcionales

Iguales en las 8 configuraciones (2 motores × 2 proveedores × 2 representaciones):

| Prueba | Resultado |
|---|---|
| Ingesta | 15.000 productos, índice completo antes de aceptar consultas |
| Idempotencia de la ingesta | Repetirla no cambia el recuento |
| Fidelidad del índice | Top-10 del HNSW = top-10 exacto, salvo Chroma con local · `completo` (0,996) |
| Filtros de marca | Las 4 consultas filtradas devuelven 10 resultados, todos de la marca pedida, con todas las búsquedas (densa, híbrida de la aplicación e híbrida integrada) |
| Eventos | 24 eventos aplicados dos veces: recuento 15.000 → 15.000 → 15.000, sin fallos de visibilidad por ID, por búsqueda densa ni por búsqueda híbrida (también desde otro proceso) |

## Atribución de errores

Con la búsqueda exacta como oráculo, el índice queda descartado en todas las consultas. Cada fallo se asigna a su capa (análisis con `scripts/analizar_errores.py`):

| Fallo | Capa | Evidencia |
|---|---|---|
| «botines marrones mujer tacon medio» (nDCG 0,41 con OpenAI · `completo`) | Representación | Recupera botines marrones de mujer con cualquier tacón: el vecino exacto ya ignora «tacón medio» |
| «cámaras bridge baratas» (0,47) | Representación y datos | Deriva hacia cámaras de seguridad y webcams; el catálogo no tiene precio, así que «baratas» no puede satisfacerse |
| «estantes sin taladro habitacion» con local · `completo` (0,10, frente a 0,83 con OpenAI) | Representación | Ver [Modelo local frente a cloud](local-vs-cloud.md#por-qué-completo-empeora-con-el-modelo-local) |
| «disfraz halloween talla grande hombre» (0 en todos los densos) | Datos | El único Exact juzgado es una blusa de mujer: un juicio incoherente con la consulta |
| Altas de los eventos en el top-1 de 4 consultas; el duplicado DEV-DUP-001 | Consistencia | Tras los eventos, productos nuevos sin juicio ocupan las primeras posiciones, y una ficha modificada deja de ser el vecino más próximo de su duplicado. Por eso se mide sobre el catálogo inicial |

## Reproducir los experimentos

Todas las configuraciones, en el orden de la [metodología](metodologia.md#5-orden-de-ejecución). Las órdenes se lanzan como explica [Instalación](../instalacion/README.md#cómo-se-ejecutan-las-órdenes); aquí, en el equipo:

```bash
# Para cada motor (qdrant, chroma, postgres, opensearch) y proveedor (openai, local):
python -m aurum ingestar --recrear --motor qdrant --proveedor openai   # catálogo inicial (embeddings de la caché)
python -m aurum evaluar            --motor qdrant --proveedor openai   # calidad, fidelidad y latencia
python -m aurum hibrido            --motor qdrant --proveedor openai   # BM25, denso e híbridos (aplicación y los integrados del motor)
python -m aurum eventos            --motor qdrant --proveedor openai --representacion completo   # y titulo
python -m aurum duplicados         --motor qdrant --proveedor openai --representacion completo
python -m aurum resultados         --motor qdrant --proveedor openai --representacion completo

# Después, una vez:
python scripts/experimentos/medir_latencia.py --motores qdrant chroma              # latencia en la misma sesión (latencia_motores.json)
python scripts/experimentos/medir_latencia.py --motores qdrant chroma postgres     # ídem, con PostgreSQL (latencia_motores__postgres.json)
python scripts/experimentos/medir_filtro_postgres.py                               # filtro de marca en PostgreSQL (con la ingesta hecha)
python scripts/experimentos/medir_latencia.py --motores qdrant chroma postgres opensearch --salida latencia_motores__opensearch.json
python scripts/experimentos/medir_filtro_opensearch.py                             # filtro de marca en OpenSearch (con la ingesta hecha)
python scripts/experimentos/medir_bm25.py                                          # optimización del BM25 de la aplicación (bm25_variantes.json)
python scripts/experimentos/lanzar_escala.py                                      # escala.json: 1.500 a 150.000 productos (horas)
uv run --with matplotlib python scripts/grafica_escala.py             # docs/img/escala_latencia.png
python scripts/analizar_errores.py --proveedor openai --representacion completo   # nDCG por consulta y top-10 con etiquetas
uv run --with matplotlib python scripts/graficas_comparativa.py       # docs/img/comparativa_ndcg.png y comparativa_latencia.png
uv run --with matplotlib python scripts/grafica_hibrida.py            # docs/img/comparativa_hibrida.png y latencia_hibrida.png

# Tiempos de ingesta repetidos (unos 75 min: reingesta desde cero 5 veces cada configuración):
python scripts/experimentos/medir_tiempos.py --repeticiones 5                      # resultados/experimentos/tiempos_ingesta.json
python scripts/experimentos/medir_tiempos.py --repeticiones 5 --motores postgres --salida tiempos_ingesta__postgres.json
python scripts/experimentos/medir_tiempos.py --repeticiones 5 --motores opensearch --salida tiempos_ingesta__opensearch.json
uv run --with matplotlib python scripts/grafica_tiempos.py            # docs/img/tiempos_ingesta.png

# Reordenación con cross-encoder, representación completo (horas en CPU con el modelo fuerte;
# se puede trocear con --modelos y --busquedas: cada ejecución completa el JSON anterior):
python -m aurum reordenar --motor qdrant --proveedor openai --representaciones completo   # y chroma, y local
uv run --with matplotlib python scripts/grafica_reordenacion.py       # docs/img/comparativa_reordenacion.png y latencia_reordenacion.png
```

Con la caché de embeddings llena, nada de esto llama a la API ni recalcula vectores.

### Repetirlos en otro equipo

- **El código.** Cada entrega tiene su [etiqueta](../desarrollo/README.md#entregas); las imágenes de los motores y las librerías tienen la versión fijada.
- **Los datos.** `datos/` y `cache/` no están en el repositorio: hay que copiarlos. Sin `cache/`, los embeddings de OpenAI se vuelven a pedir, y se pagan.
- **Los resultados.** Las órdenes escriben sobre los ficheros existentes. Para comparar dos equipos, conviene guardar antes `resultados/`, o dar otro nombre con `--salida` en los scripts que lo admiten.
- **El equipo.** La medición de escala anota en `escala.json` los núcleos, la memoria y la memoria de Docker.

El informe en PDF se genera a partir de `informe/informe.md` (necesita Microsoft Edge o Google Chrome, y conexión para dibujar el diagrama):

```bash
uv run --with markdown python scripts/generar_informe.py
```

## Ficheros de resultados

```
resultados/
├── resultados_busqueda.csv        ← ficheros de la entrega: configuración de config.toml
├── resultados_duplicados.csv
├── metricas_desarrollo.json          (incluye la comparativa de todas las configuraciones evaluadas)
├── consultas_filtradas.json
├── <proveedor>__<representacion>/ ← los mismos ficheros para cada configuración probada en Qdrant,
│                                     más resultados_duplicados__<regla>.csv por variante de regla y
│                                     resultados_busqueda__<busqueda>.csv y consultas_filtradas__<busqueda>.json
│                                     por búsqueda (densa, hibrida-aplicacion, hibrida-motor)
├── chroma__<proveedor>__<repr>/   ← lo mismo en Chroma
├── postgres__<proveedor>__<repr>/ ← lo mismo en PostgreSQL
├── opensearch__<proveedor>__<repr>/ ← lo mismo en OpenSearch
└── experimentos/                  ← detalle de cada ejecución (JSON)
```

Formato de los JSON de `experimentos/`. Ojo: `por_consulta` es un **diccionario** indexado por `query_id`, no una lista.

| Fichero | Claves principales |
|---|---|
| `ingesta__<coleccion>.json` | `coleccion`, `proveedor`, `modelo`, `dimension`, `representacion`, `productos`, `textos_calculados_en_esta_ejecucion`, `llamadas_api`, `segundos_embeddings`, `segundos_crear_coleccion`, `segundos_ingesta`, `segundos_indexacion`, `estado_final`, `entorno`. Es una sola ejecución: la última. Los de la muestra (`__muestra`) son de la entrega 1 y no tienen `segundos_crear_coleccion` ni `segundos_indexacion` |
| `tiempos_ingesta.json` | Mediciones repetidas de la ingesta (`scripts/experimentos/medir_tiempos.py`): `repeticiones`, `orden`, `cache_completa`, `entorno` por motor; `configuraciones` (lista por motor, proveedor y representación: cada medida con `n`, `media`, `minimo`, `maximo`, `desviacion` y lo mismo separado en `primera` y `segunda` posición de su ejecución); `procesos` (`segundos_proceso` y `segundos_resto` por motor y proveedor); `mediciones` (cada repetición) |
| `evaluacion__<coleccion>.json` | `media` (`ndcg_at_10`, `recall_at_10`, `mrr_at_10`, `juzgados_en_top10`); `por_consulta`: `{query_id: {consulta, ndcg_at_10, recall_at_10, mrr_at_10, juzgados_en_top10, recuperados}}`, con `recuperados` = lista ordenada de `product_id`; `fidelidad_ann`; `latencia`; `configuracion`; `entorno` |
| `evaluacion__bm25__<representacion>.json` | `media`, `por_consulta` (mismo formato) y `configuracion` |
| `hibrido__<coleccion>.json` | `configuracion` (con `k_rrf`, `candidatos_por_ranking` y `bm25_evaluados`); `media`: `{bm25, denso, hibrido}`, más `bm25_motor` e `hibrido_motor` en Qdrant; `barrido_k_rrf` y, en Qdrant, `barrido_k_rrf_motor`; `frente_al_denso`; `por_consulta`: `{query_id: {consulta, ndcg_<sistema>, solape_denso_bm25_top10}}`; `latencia_ms`: `{hibrido, hibrido_motor: {p50, p95, mediciones}, construccion_indice_bm25_aplicacion_s}`; `entorno`. En PostgreSQL hay además las claves de la variante `tsvector` (`bm25_tsvector`, `hibrido_tsvector`) |
| `comparativa_hibrida__[<motor>__]<proveedor>.json` | **Lista**: `{motor, proveedor, representacion, sistema, ndcg_at_10, recall_at_10, mrr_at_10, juzgados_en_top10}`, con `sistema` = `bm25`, `denso` o `hibrido` |
| `reordenacion__<coleccion>.json` | `configuracion` (con `modelos_reordenacion`, `candidatos`, `barrido_candidatos` y `max_longitud`); `media`: `{busqueda: {base, <modelo>}}` con `busqueda` = `densa`, `hibrida-aplicacion` y, en Qdrant, `hibrida-motor`; `frente_a_la_base` (consultas que mejoran, empeoran o quedan igual); `barrido_candidatos`: `{busqueda: {modelo: [{candidatos, ndcg_at_10, …}]}}`; `por_consulta`: `{busqueda: {query_id: {consulta, ndcg_base, ndcg_<modelo>}}}`; `latencia_ms`: `{reordenacion: {densa: {modelo: {p50, p95, mediciones}}}, carga_modelo_s, que_mide}`; `entorno` |
| `comparativa_reordenacion__[<motor>__]<proveedor>.json` | **Lista**: `{motor, proveedor, representacion, busqueda, sistema, ndcg_at_10, recall_at_10, mrr_at_10, juzgados_en_top10}`, con `sistema` = el modelo o `base` |
| `comparativa__[chroma__]<proveedor>.json` | **Lista** de sistemas: `{sistema, ndcg_at_10, recall_at_10, mrr_at_10, juzgados_en_top10}`, más `fidelidad_ann`, `p50_ms` y `p95_ms` en los densos |
| `comparativa_8_configuraciones.json`, `latencia_motores.json` | Resumen de las 8 configuraciones y latencia de los dos motores en la misma sesión |
| `latencia_motores__postgres.json`, `tiempos_ingesta__postgres.json` | Mismo formato que los anteriores, con PostgreSQL |
| `latencia_motores__opensearch.json`, `tiempos_ingesta__opensearch.json` | Mismo formato, con OpenSearch |
| `escala.json` | `medidas`: una por motor, tamaño, texto y pasada, con `carga`, `arranque`, `disco`, `incremental`, `latencia` (`todas`, `sin_filtro`, `con_filtro`), `fidelidad` y memoria; `equipo` y `heaps` |
| `filtro_opensearch__<coleccion>.json` | Por tipo de marca (propia o ajena): resultados devueltos, listas cortas, coincidencia con la exacta y latencia |
| `filtro_postgres__<coleccion>.json` | Por escenario (`planificador`, `hnsw_forzado`), modo de `iterative_scan` y tipo de marca (propia o ajena): resultados devueltos, listas vacías, coincidencia con la exacta, latencia y plan de la consulta |
| `eventos__<coleccion>.json` | Recuentos, `idempotente`, `operaciones` por tipo, `verificacion` (lista: `sequence`, `tipo`, `product_id`, `visible_por_id_ms`, `visible_por_busqueda_ms`, `visible_hibrida_aplicacion_ms`, `visible_hibrida_aplicacion_otro_proceso_ms` y, en Qdrant, `visible_hibrida_motor_ms`) y `fallos_de_visibilidad` |
| `duplicados__<coleccion>.json` | `regla_elegida`, `delta_lexico`, `reglas_calibradas_en_desarrollo` (por regla: `umbral`, TP/FP/FN/TN, `precision`, `recall`, `f1`, `errores`, `barrido`), `casos_desarrollo` y `casos_evaluacion` |

`<coleccion>` es `aurum__<proveedor>__<representacion>` en Qdrant `chroma__aurum__<proveedor>__<representacion>` en Chroma `postgres__aurum__<proveedor>__<representacion>` en PostgreSQL y `opensearch__aurum__<proveedor>__<representacion>` en OpenSearch.

```python
import json
ev = json.load(open("resultados/experimentos/evaluacion__aurum__openai__completo.json", encoding="utf-8"))
for query_id, c in ev["por_consulta"].items():
    print(query_id, c["consulta"], round(c["ndcg_at_10"], 3), c["recuperados"][:3])
```
