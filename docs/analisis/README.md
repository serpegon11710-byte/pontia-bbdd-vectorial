# Análisis y resultados

Qué se comparó, con qué método y qué salió. Los números de calidad están en una sola tabla, la de este documento; los documentos de cada bloque la comentan y añaden sus propias mediciones.

| Documento | Contenido |
|---|---|
| [Metodología](metodologia.md) | Configuraciones comparadas, pruebas, métricas, calibración de duplicados y orden de ejecución |
| [Por motor](por-motor.md) | Qdrant frente a Chroma: calidad, fidelidad del índice, latencia, eventos y filtros |
| [Por parámetro](por-parametro.md) | Representación textual, regla de duplicados y búsqueda híbrida (con el porqué de no recomendarla todavía) |
| [Modelo local frente a cloud](local-vs-cloud.md) | `multilingual-e5-small` en CPU frente a OpenAI `text-embedding-3-small` |
| [Conclusiones](../conclusiones.md) | La configuración recomendada y su `config.toml` |

## Resultados

### Calidad de la búsqueda

8 consultas de desarrollo, catálogo inicial, relevancia ESCI (para Recall y MRR cuentan como relevantes Exact y Substitute; ver [Metodología](metodologia.md#3-métricas-de-ranking)).

| Proveedor | Representación | Sistema | nDCG@10 | Recall@10 | MRR@10 | Top-10 con juicio |
|---|---|---|---|---|---|---|
| — | `titulo` | BM25 | 0,530 | 0,196 | 0,828 | 52 % |
| — | `completo` | BM25 | 0,552 | 0,187 | 0,750 | 61 % |
| local | `titulo` | Denso | 0,540 | 0,199 | 0,646 | 59 % |
| local | `titulo` | Híbrido | 0,644 | 0,251 | 0,893 | — |
| local | `completo` | Denso | 0,526 | 0,207 | 0,719 | 54 % |
| local | `completo` | Híbrido | 0,585 | 0,232 | 0,781 | — |
| OpenAI | `titulo` | Denso | 0,580 | 0,199 | 0,875 | 58 % |
| OpenAI | `titulo` | Híbrido | 0,619 | 0,238 | 0,889 | — |
| **OpenAI** | **`completo`** | **Denso** | **0,625** | **0,232** | **0,875** | 61 % |
| OpenAI | `completo` | Híbrido | 0,662 | 0,253 | 0,875 | — |

- **Denso** es la búsqueda de la aplicación: el vecino más próximo en la base de datos vectorial. **Híbrido** fusiona con RRF el ranking denso y el de BM25 (`k = 60`, 50 candidatos de cada uno), y solo existe como evaluación (orden `hibrido`).
- **Los dos motores dan la misma calidad:** BM25 y denso son idénticos en Qdrant y en Chroma, en las 4 combinaciones. El híbrido también, salvo con el modelo local en Chroma: 0,645 con `titulo` y 0,589 con `completo` ([Por motor](por-motor.md)).
- **En negrita, la configuración recomendada** ([Conclusiones](../conclusiones.md)). El híbrido mide mejor, pero no se recomienda todavía; el motivo está en [Por parámetro](por-parametro.md#búsqueda-híbrida).
- **«Top-10 con juicio»** es la fracción de los resultados con juicio de relevancia; el resto cuenta como irrelevante, así que las métricas son una cota inferior. La orden `hibrido` no la registra.
- **Con 8 consultas, una sola mueve la media unas 0,04:** las diferencias pequeñas no son concluyentes.

![nDCG@10 por configuración y motor](../img/comparativa_ndcg.png)

![nDCG@10 de BM25, denso e híbrido por configuración](../img/comparativa_hibrida.png)

### Detección de duplicados

Regla `score_lexico`, umbral calibrado solo con las 14 altas de desarrollo. Idéntico en Qdrant y en Chroma.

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
| Filtros de marca | Las 4 consultas filtradas devuelven 10 resultados, todos de la marca pedida |
| Eventos | 24 eventos aplicados dos veces: recuento 15.000 → 15.000 → 15.000, sin fallos de visibilidad por ID ni por búsqueda |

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
# Para cada motor (qdrant, chroma) y proveedor (openai, local):
python -m aurum ingestar --recrear --motor qdrant --proveedor openai   # catálogo inicial (embeddings de la caché)
python -m aurum evaluar            --motor qdrant --proveedor openai   # calidad, fidelidad y latencia
python -m aurum hibrido            --motor qdrant --proveedor openai   # BM25, denso e híbrido
python -m aurum eventos            --motor qdrant --proveedor openai --representacion completo   # y titulo
python -m aurum duplicados         --motor qdrant --proveedor openai --representacion completo
python -m aurum resultados         --motor qdrant --proveedor openai --representacion completo

# Después, una vez:
python scripts/medir_latencia.py                                      # latencia de los dos motores en la misma sesión
python scripts/analizar_errores.py --proveedor openai --representacion completo   # nDCG por consulta y top-10 con etiquetas
uv run --with matplotlib python scripts/graficas_comparativa.py       # docs/img/comparativa_ndcg.png y comparativa_latencia.png
uv run --with matplotlib python scripts/grafica_hibrida.py            # docs/img/comparativa_hibrida.png
```

Con la caché de embeddings llena, nada de esto llama a la API ni recalcula vectores.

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
│                                     más resultados_duplicados__<regla>.csv por variante de regla
├── chroma__<proveedor>__<repr>/   ← lo mismo en Chroma
└── experimentos/                  ← detalle de cada ejecución (JSON)
```

Formato de los JSON de `experimentos/`. Ojo: `por_consulta` es un **diccionario** indexado por `query_id`, no una lista.

| Fichero | Claves principales |
|---|---|
| `ingesta__<coleccion>.json` | `coleccion`, `proveedor`, `modelo`, `dimension`, `representacion`, `productos`, `textos_calculados_en_esta_ejecucion`, `llamadas_api`, `segundos_embeddings`, `segundos_ingesta`, `estado_final`, `entorno` |
| `evaluacion__<coleccion>.json` | `media` (`ndcg_at_10`, `recall_at_10`, `mrr_at_10`, `juzgados_en_top10`); `por_consulta`: `{query_id: {consulta, ndcg_at_10, recall_at_10, mrr_at_10, juzgados_en_top10, recuperados}}`, con `recuperados` = lista ordenada de `product_id`; `fidelidad_ann`; `latencia`; `configuracion`; `entorno` |
| `evaluacion__bm25__<representacion>.json` | `media`, `por_consulta` (mismo formato) y `configuracion` |
| `hibrido__<coleccion>.json` | `configuracion` (con `k_rrf` y `candidatos_por_ranking`); `media`: `{bm25, denso, hibrido}`; `barrido_k_rrf`; `frente_al_denso`; `por_consulta`: `{query_id: {consulta, ndcg_bm25, ndcg_denso, ndcg_hibrido, solape_denso_bm25_top10}}`; `latencia_ms`; `entorno` |
| `comparativa_hibrida__[<motor>__]<proveedor>.json` | **Lista**: `{motor, proveedor, representacion, sistema, ndcg_at_10, recall_at_10, mrr_at_10, juzgados_en_top10}`, con `sistema` = `bm25`, `denso` o `hibrido` |
| `comparativa__[chroma__]<proveedor>.json` | **Lista** de sistemas: `{sistema, ndcg_at_10, recall_at_10, mrr_at_10, juzgados_en_top10}`, más `fidelidad_ann`, `p50_ms` y `p95_ms` en los densos |
| `comparativa_8_configuraciones.json`, `latencia_motores.json` | Resumen de las 8 configuraciones y latencia de los dos motores en la misma sesión |
| `eventos__<coleccion>.json` | Recuentos, `idempotente`, `operaciones` por tipo, `verificacion` (lista: `sequence`, `tipo`, `product_id`, `visible_por_id_ms`, `visible_por_busqueda_ms`) y `fallos_de_visibilidad` |
| `duplicados__<coleccion>.json` | `regla_elegida`, `delta_lexico`, `reglas_calibradas_en_desarrollo` (por regla: `umbral`, TP/FP/FN/TN, `precision`, `recall`, `f1`, `errores`, `barrido`), `casos_desarrollo` y `casos_evaluacion` |

`<coleccion>` es `aurum__<proveedor>__<representacion>` en Qdrant y `chroma__aurum__<proveedor>__<representacion>` en Chroma.

```python
import json
ev = json.load(open("resultados/experimentos/evaluacion__aurum__openai__completo.json", encoding="utf-8"))
for query_id, c in ev["por_consulta"].items():
    print(query_id, c["consulta"], round(c["ndcg_at_10"], 3), c["recuperados"][:3])
```
