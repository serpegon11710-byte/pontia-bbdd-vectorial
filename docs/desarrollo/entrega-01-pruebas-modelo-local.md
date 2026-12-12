# Pruebas con el modelo local

Segundo proveedor de la entrega 1: embeddings calculados en el propio equipo con `intfloat/multilingual-e5-small`, sin claves ni coste por uso. Se compara con OpenAI en la prueba 7.

## Instalación

1. Instalar las dependencias del proyecto (README, «Instalación»). `sentence-transformers` instala `torch` en su versión para CPU.
2. No hay que descargar el modelo a mano: la primera vez que se usa, `sentence-transformers` lo descarga de Hugging Face (unos 470 MB) a su caché, fuera del repositorio (`~/.cache/huggingface`). Para descargarlo por adelantado:

   ```bash
   python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('intfloat/multilingual-e5-small')"
   ```

3. Elegir el proveedor local: `proveedor = "local"` en `config.toml`.

## Características del modelo

| Propiedad | Valor |
|---|---|
| Dimensión | 384 |
| Longitud máxima | 512 tokens (los textos más largos se cortan) |
| Prefijos | `query: ` para consultas y `passage: ` para productos, como requiere la familia e5 |
| Normalización | Vectores de norma 1; métrica coseno |
| Ejecución | CPU (`torch` 2.15.0+cpu) |

## Registro de pruebas

### Prueba 1 — Ingesta de la muestra (2026-12-10, 11:49–12:06)

Ingesta de los 1.500 productos de `catalogo_muestra.csv` con las dos representaciones, en CPU (Intel i7-6700HQ, 4 núcleos). Se hizo antes de disponer de una clave de OpenAI válida, para probar sin coste el código de Qdrant y medir el tiempo de cálculo en este equipo.

```bash
python -m aurum ingestar --proveedor local --muestra --representaciones titulo completo
```

**Primer intento: fallo de indexación.** La colección `titulo` quedó con los 1.500 puntos y estado `green`, pero con 0 vectores indexados. El umbral de indexación (`indexing_threshold`, entonces 1.000 KB) se aplica a cada segmento, y los 4 segmentos de la muestra tenían unos 576 KB cada uno. La espera de indexación agotó su tiempo y rechazó la colección en lugar de aceptar consultas sin índice. Se bajó el umbral a 100 KB (ver [Investigación y desarrollo](entrega-01-investigacion-y-desarrollo.md)).

**Segundo intento: correcto.**

| Colección | Textos calculados | Tiempo de embeddings | Tiempo de ingesta | Estado final |
|---|---|---|---|---|
| `aurum__local__titulo__muestra` | 0 (todos en caché del primer intento) | 0,6 s | 1,1 s | `green`, 1.500/1.500 indexados |
| `aurum__local__completo__muestra` | 1.384 textos distintos | 444,5 s | 0,7 s | `green`, 1.500/1.500 indexados |

**Conclusiones:**

- El coste de esta configuración está en el cálculo de embeddings, no en Qdrant: la ingesta tarda alrededor de un segundo.
- Con `completo`, el equipo calcula unos **3 textos por segundo** (textos largos, cortados a 512 tokens). Para el catálogo completo, unos 80 minutos.
- La caché funciona: al repetir la ingesta de `titulo` no se recalculó ningún vector.

### Prueba 2 — Ingesta del catálogo completo (2026-12-10, 12:16–13:33)

```bash
python -m aurum ingestar --proveedor local --representaciones titulo completo
```

Se ejecutó en segundo plano mientras se trabajaba con OpenAI; las latencias de OpenAI ya estaban medidas.

| Colección | Textos calculados | Tiempo de embeddings (aprox.) | Estado final |
|---|---|---|---|
| `aurum__local__titulo` | 13.477 (1.523 ya en caché por la muestra) | 13 min (12:16–12:29), unos 17 textos/s | `green`, 15.000 puntos indexados |
| `aurum__local__completo` | 12.377 (2.623 ya en caché) | 63 min (12:30–13:32), unos 3,3 textos/s | `green`, 15.000 puntos indexados |

- La estimación de la prueba 1 (unos 80 minutos para `completo`) fue algo pesimista: la caché de la muestra y los textos repetidos ahorraron parte del cálculo.
- Los tiempos salen del log de la ejecución. El JSON de `resultados/experimentos/ingesta__aurum__local__*.json` se sobrescribió con la repetición de la prueba 3, que no calculó nada.

### Prueba 3 — Repetición de la ingesta: idempotencia y caché (2026-12-10, 13:33–13:35)

La misma orden, repetida al empezar la ejecución desatendida de la tarde: todos los vectores salieron de la caché (0 calculados), la ingesta tardó unos 2 minutos en total y las dos colecciones siguieron con 15.000 puntos.

Observación: tras repetir el *upsert*, Qdrant informó de más vectores indexados que puntos (15.768 en `titulo` y 16.280 en `completo`). Son versiones antiguas de los puntos sobrescritos, que el optimizador todavía no había eliminado de los segmentos; el recuento de puntos, que es lo que se verifica, sigue siendo 15.000.

### Prueba 4 — Calidad, fidelidad ANN y latencia (2026-12-10, 13:35–13:36)

```bash
python -m aurum evaluar --proveedor local --representaciones titulo completo
```

Sobre el **catálogo original** (sin eventos), con la CPU libre (ver el orden de ejecución en el [diseño experimental](../analisis/metodologia.md)).

| Sistema | nDCG@10 | Recall@10 | MRR@10 | Top-10 con juicio | Fidelidad ANN | p50 | p95 |
|---|---|---|---|---|---|---|---|
| BM25 · titulo | 0,530 | 0,196 | 0,828 | 52 % | — | — | — |
| local · titulo | 0,540 | 0,199 | 0,646 | 59 % | 1,000 | 29,9 ms | 46,4 ms |
| BM25 · completo | 0,552 | 0,187 | 0,750 | 61 % | — | — | — |
| local · completo | 0,526 | 0,207 | 0,719 | 54 % | 1,000 | 29,9 ms | 48,4 ms |

Con este modelo, `completo` queda por debajo de `titulo` y de BM25, al contrario que con OpenAI: se analiza en la prueba 6.

### Prueba 5 — Eventos, duplicados y resultados (2026-12-10, 13:40–13:44)

```bash
python -m aurum eventos --proveedor local --representacion <titulo|completo>
python -m aurum duplicados --proveedor local --representacion <titulo|completo>
python -m aurum resultados --proveedor local --representacion <titulo|completo>
```

Sobre el **catálogo final** (con los eventos aplicados).

**Eventos:** en las dos representaciones, recuento 15.000 → 15.000 → 15.000 (esperado 15.000), aplicación idempotente y 0 fallos de visibilidad.

**Duplicados** (calibrados solo con desarrollo):

| Representación | Regla | Umbral | Precision | Recall | F1 | Evaluación: marcadas como duplicado |
|---|---|---|---|---|---|---|
| `titulo` | `score` | 0,9722 | 1,000 | 0,857 | 0,923 | — |
| `titulo` | `score_lexico` (elegida) | 0,9431 | 1,000 | 1,000 | 1,000 | 1 de 14 |
| `completo` | `score` | 0,9111 | 0,857 | 0,857 | 0,857 | — |
| `completo` | `score_lexico` (elegida) | 0,9111 | 1,000 | 1,000 | 1,000 | 2 de 14 |

Los umbrales son mucho más altos que con OpenAI (0,7352 con `completo`): los scores coseno de e5-small se concentran en valores altos, así que el umbral no se puede trasladar de un modelo a otro.

**Filtros:** en las dos representaciones, las 4 consultas filtradas devuelven 10 resultados, todos de la marca pedida.

### Prueba 6 — Por qué `completo` empeora con e5-small (2026-12-10, 15:19–15:22)

Con OpenAI, `completo` mejora a `titulo` (+0,045 de nDCG); con e5-small, lo empeora (−0,014) y queda por debajo de BM25. Se analizó con dos comprobaciones: el nDCG por consulta y la longitud en tokens de los textos.

**nDCG@10 por consulta:**

| Consulta | BM25 · completo | OpenAI · completo | local · titulo | local · completo |
|---|---|---|---|---|
| base tapizada 160x200 sin patas | 0,730 | 0,731 | 0,671 | 0,628 |
| botines marrones mujer tacon medio | 0,156 | 0,412 | 0,211 | 0,315 |
| convertibles 2 en 1 portátil tactil | 0,790 | 0,643 | 0,738 | 0,766 |
| cámaras bridge baratas | 0,232 | 0,468 | 0,337 | 0,497 |
| disfraz halloween talla grande hombre | 0,042 | 0,000 | 0,000 | 0,000 |
| **estantes sin taladro habitacion** | 0,697 | 0,832 | 0,409 | **0,095** |
| funda ipad air 4 sin tapa | 0,766 | 0,939 | 0,950 | 0,905 |
| lentejas sin gluten | 1,000 | 0,976 | 1,000 | 1,000 |

- En 5 de las 8 consultas, `completo` iguala o mejora a `titulo` con e5-small. **La caída media se concentra en una sola consulta**, «estantes sin taladro habitacion», que pasa de 0,409 a 0,095.
- Con solo 8 consultas, una consulta mueve la media unas 0,04: la diferencia entre `titulo` y `completo` del modelo local no es concluyente.

**Longitud de los textos** (tokenizador de e5-small, límite 512):

| Representación | Mediana | p90 | Máximo | Textos cortados (> 512) |
|---|---|---|---|---|
| `titulo` | 43 | 67 | 184 | 0 (0 %) |
| `completo` | 243 | 703 | 1.270 | 3.651 (24,3 %) |

**El fallo de «estantes sin taladro»:** en el top-10 de `local · completo` hay 8 productos ajenos a la consulta, casi todos libros, discos y películas con textos de 7 a 17 tokens, varios con «sin» en el título («La buena cocina sin sal», «Máscaras sin nombre», «Angeles sin alas»). Solo hay un Exact (posición 4). Los 30 Exact juzgados tienen textos largos, de 275 a 769 tokens; muchos se cortan. OpenAI, con los mismos textos, coloca 8 Exact en el top-10.

**Atribución: representación.** El índice queda descartado (fidelidad ANN = 1,000). La causa está en cómo e5-small representa la consulta y los productos:

1. **Asimetría de longitud.** Una consulta corta se parece más a un texto corto que a uno largo cuyo vector promedia muchos temas (medidas, materiales, instrucciones). Los productos de catálogo con textos mínimos (libros, música) salen favorecidos frente a fichas largas y detalladas.
2. **Peso de la palabra «sin».** El modelo pequeño se agarra a la coincidencia superficial «sin + sustantivo» en lugar de a la intención (estantes que no requieren taladrar).
3. **El corte a 512 tokens agrava**, pero no explica por sí solo el fallo: también se pierden Exact de menos de 512 tokens (por ejemplo, B09B1RP7G1, de 357 tokens, está en el top-10 con `titulo` y desaparece con `completo`).

OpenAI admite hasta 8.191 tokens por texto, así que no corta ninguno, y su modelo, mayor, resiste mejor la dilución.

### Prueba 7 — Comparación OpenAI frente a modelo local (2026-12-10)

Comparación de las dos configuraciones de cada proveedor con el mismo protocolo ([diseño experimental](../analisis/metodologia.md)), los mismos datos y el mismo índice (Qdrant, HNSW con los mismos parámetros). Fuentes: pruebas 2 a 6 de este documento y pruebas 2, 5 y 7 de [Pruebas con OpenAI](entrega-01-pruebas-openai.md).

**Calidad del ranking** (8 consultas de desarrollo, catálogo original):

| Sistema | nDCG@10 | Recall@10 | MRR@10 | Top-10 con juicio |
|---|---|---|---|---|
| BM25 · titulo | 0,530 | 0,196 | 0,828 | 52 % |
| BM25 · completo | 0,552 | 0,187 | 0,750 | 61 % |
| local · titulo | 0,540 | 0,199 | 0,646 | 59 % |
| local · completo | 0,526 | 0,207 | 0,719 | 54 % |
| OpenAI · titulo | 0,580 | 0,199 | 0,875 | 58 % |
| **OpenAI · completo** | **0,625** | **0,232** | **0,875** | 61 % |

**Coste y operación:**

| Aspecto | OpenAI (`text-embedding-3-small`) | Local (`multilingual-e5-small`) |
|---|---|---|
| Dimensión | 1.536 | 384 (4 veces menos memoria por vector) |
| Longitud máxima | 8.191 tokens: no se corta ningún texto | 512 tokens: se corta el 24 % de los textos `completo` |
| Embeddings del catálogo, `titulo` | 174 s | 13 min |
| Embeddings del catálogo, `completo` | 230 s | 63 min |
| Coste por uso | De pago por token; requiere clave | Ninguno; sin clave |
| Dependencia externa | API de OpenAI (red, disponibilidad, cambios del modelo) | Ninguna tras descargar el modelo (unos 470 MB) |
| Búsqueda en Qdrant (p50 / p95) | 30,6–33,7 ms / 48–56 ms | 29,9 ms / 46–48 ms |
| Fidelidad ANN | 1,000 | 1,000 |

La latencia medida es solo la de la búsqueda en Qdrant, con el vector de la consulta ya calculado; no incluye codificar la consulta, que con OpenAI exige una llamada a la API y con el modelo local un cálculo en la CPU.

**Duplicados** (regla elegida `score_lexico`, calibrada solo con desarrollo):

| Configuración | Umbral | F1 en desarrollo | Evaluación: marcadas como duplicado |
|---|---|---|---|
| OpenAI · titulo | 0,8095 | 0,857 | 2 de 14 |
| OpenAI · completo | 0,7352 | 1,000 | 2 de 14 |
| local · titulo | 0,9431 | 1,000 | 1 de 14 |
| local · completo | 0,9111 | 1,000 | 2 de 14 |

**Lectura:**

1. **OpenAI · completo es la mejor configuración en las tres métricas** y la única que mejora claramente a BM25 (+0,073 de nDCG). Se mantiene como configuración final del sistema.
2. **El modelo local no supera a BM25 de forma consistente.** Con `titulo` gana por 0,010 de nDCG, pero pierde en MRR (0,646 frente a 0,828): coloca peor el primer resultado relevante. Con `completo` queda por debajo en nDCG. La causa principal está analizada en la prueba 6 (sesgo hacia textos cortos y peso de «sin»), agravada por el corte a 512 tokens.
3. **El índice no explica ninguna diferencia:** la fidelidad ANN es 1,000 en todas las configuraciones y la latencia de búsqueda es equivalente. Las diferencias de calidad vienen de la representación (modelo y texto codificado).
4. **En duplicados, los dos modelos funcionan en desarrollo**, pero los umbrales no son trasladables: e5-small concentra los scores en valores altos (0,91–0,94) y OpenAI los reparte más (0,74–0,81). Cada modelo necesita su propia calibración.
5. **Con 8 consultas, las diferencias pequeñas no son concluyentes:** una sola consulta mueve la media unas 0,04 (prueba 6). Las diferencias entre OpenAI · completo y el resto (0,045 a 0,10 de nDCG) son más estables, porque se repiten en varias consultas.

**Recomendación para quien necesite una alternativa sin coste ni clave:** el modelo local con `titulo`. Su calidad es comparable a la de `completo` (diferencias no concluyentes), calcula los embeddings unas 5 veces más rápido (13 frente a 63 minutos), no corta ningún texto y evita el sesgo hacia textos cortos de la prueba 6. A cambio, rinde claramente por debajo de OpenAI · completo y apenas mejora a BM25: para este catálogo en español, un modelo local mayor (por ejemplo, de la misma familia en tamaño *base* o *large*) sería el siguiente experimento razonable.
