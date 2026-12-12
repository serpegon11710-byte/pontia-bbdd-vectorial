# Búsqueda híbrida: BM25 + vectores

Corresponde a la entrega 6. Desde la entrega 1, el sistema denso se compara con un baseline léxico BM25 sobre el mismo texto. Los dos fallan en consultas distintas: el BM25 acierta cuando la consulta repite palabras del título («estantes sin taladro»), y el denso cuando la relación es de significado («cámaras bridge baratas»). La entrega 6 los combina en una sola búsqueda y la compara, con las mismas consultas y métricas, con cada uno por separado.

## Decisiones

| Decisión | Elección | Motivo |
|---|---|---|
| Cómo se combinan | Reciprocal Rank Fusion (RRF; Cormack, Clarke y Büttcher, 2009): cada producto suma `1 / (k + posición)` en cada ranking en el que aparece (`aurum/hibrido.py`) | Solo usa posiciones. El score de BM25 no tiene límite superior y el coseno va de −1 a 1: sumarlos exigiría normalizar y elegir pesos, y con 8 consultas de desarrollo no hay datos para ajustarlos |
| Constante `k` | 60, el valor del artículo original (`[hibrido] k_rrf` en `config.toml`) | Se fija de antemano, sin ajustarla con las consultas de desarrollo. El barrido de `k` (10, 30, 60 y 100) solo se registra como sensibilidad |
| Candidatos | Los 50 primeros de cada ranking (`[hibrido] candidatos`) | Un producto que un sistema deja en la posición 15 puede subir si el otro también lo encuentra |
| Empates | Decide la mejor posición alcanzada y, si persiste, el ranking denso | Resultado determinista |
| BM25 | El de las entregas anteriores (`aurum/lexico.py`), en Python y sobre el CSV del catálogo | Es el mismo baseline con el que se compara el denso desde la entrega 1 |
| Comparación | La orden `hibrido` calcula los tres sistemas en la misma ejecución: el denso y el BM25 que se comparan son los mismos rankings que se fusionan | Lo que cambia entre los tres es solo la fusión |

## Uso

```bash
python -m aurum hibrido --proveedor openai                    # Qdrant, las dos representaciones
python -m aurum hibrido --motor chroma --proveedor local
uv run --with matplotlib python scripts/grafica_hibrida.py      # docs/img/comparativa_hibrida.png
```

Cada ejecución escribe `resultados/experimentos/hibrido__<colección>.json`, con las medias, el barrido de `k`, el resultado consulta a consulta, la latencia y el entorno, y `comparativa_hibrida__[<motor>__]<proveedor>.json`, con la tabla resumida. Los ficheros oficiales de `resultados/` no cambian: la configuración final sigue siendo la densa.

## Hallazgo previo: el estado de la colección cambia la evaluación

En la primera ejecución, el denso dio peor que en la entrega 5. Con OpenAI y `completo`, el nDCG@10 bajó de 0,625 a 0,535, y lo mismo pasó en Qdrant y en Chroma.

La causa es el orden del protocolo ([Diseño experimental](../analisis/metodologia.md)): la evaluación se hace sobre el catálogo inicial, y después se aplican los eventos. Las colecciones guardaban ya el estado posterior a los eventos. En 4 de las 8 consultas, un producto añadido por los eventos (`AURUM-NEW-005` a `AURUM-NEW-008`) entraba en el top-10. Como no tiene juicio de relevancia, cuenta como no relevante y desplaza a uno que sí lo era. El BM25, en cambio, se calcula sobre el CSV inicial, así que la comparación tampoco era justa.

Por eso la búsqueda híbrida se evalúa en el orden del protocolo, en los dos motores y con los dos proveedores:
1. `ingestar --recrear`, con los embeddings de la caché y sin llamadas a la API.
2. `hibrido`.
3. `eventos`, para dejar las colecciones como estaban. En las 4 combinaciones de motor y proveedor el resultado fue idempotente, con 15.000 puntos y 0 fallos de visibilidad.

Con las colecciones en ese estado, el denso coincide exactamente con la entrega 5 en nDCG, Recall y MRR, en las 8 configuraciones.

## Resultados (2026-12-11)

Calidad sobre las 8 consultas de desarrollo, en Qdrant:

| Configuración | Sistema | nDCG@10 | Recall@10 | MRR@10 |
|---|---|---|---|---|
| OpenAI · `titulo` | BM25 | 0,530 | 0,196 | 0,828 |
| | Denso | 0,580 | 0,199 | 0,875 |
| | **Híbrido** | **0,619** | **0,238** | **0,889** |
| OpenAI · `completo` | BM25 | 0,552 | 0,187 | 0,750 |
| | Denso | 0,625 | 0,232 | 0,875 |
| | **Híbrido** | **0,662** | **0,253** | 0,875 |
| local · `titulo` | BM25 | 0,530 | 0,196 | 0,828 |
| | Denso | 0,540 | 0,199 | 0,646 |
| | **Híbrido** | **0,644** | **0,251** | **0,893** |
| local · `completo` | BM25 | 0,552 | 0,187 | 0,750 |
| | Denso | 0,526 | 0,207 | 0,719 |
| | **Híbrido** | **0,585** | **0,232** | **0,781** |

![nDCG@10 de BM25, denso e híbrido por configuración](../img/comparativa_hibrida.png)

- **La fusión mejora a los dos sistemas en las 4 configuraciones**, en nDCG y en Recall. En MRR la mejora o empata.
- **La mayor ganancia es la del modelo local con `titulo`**: de 0,540 a 0,644 en nDCG, y de 0,646 a 0,893 en MRR. Con la fusión, el modelo gratuito supera al denso de OpenAI con `completo` (0,625), que es la configuración final.
- **La mejor configuración es OpenAI con `completo` e híbrido**, con nDCG 0,662.
- **En Chroma**, el BM25 y el denso dan lo mismo que en Qdrant. El híbrido también, salvo con el modelo local: 0,645 frente a 0,644 con `titulo`, y 0,589 frente a 0,585 con `completo`. Como el top-10 denso coincide, la diferencia solo puede venir de los candidatos entre la posición 11 y la 50.

**Consulta a consulta**, frente al denso (Qdrant):

| Configuración | Mejoran | Empeoran | Iguales |
|---|---|---|---|
| OpenAI · `titulo` | 5 | 3 | 0 |
| OpenAI · `completo` | 5 | 2 | 1 |
| local · `titulo` | 6 | 1 | 1 |
| local · `completo` | 5 | 1 | 2 |

Los casos más claros:
- «estantes sin taladro habitacion» (local, `completo`): el denso da 0,095 y el BM25 0,697, sin ningún producto en común en el top-10. La fusión sube a 0,394.
- «funda ipad air 4 sin tapa»: empeora en las 4 configuraciones (con OpenAI y `completo`, de 0,939 a 0,874). El denso ya acertaba, y la fusión mete productos del BM25 que repiten palabras pero no son relevantes.
- «disfraz halloween talla grande hombre» sigue por debajo de 0,2 en todos los sistemas. En la [atribución de errores](entrega-01-pruebas-openai.md) se clasificó como un error de los datos: un juicio de relevancia incoherente. La fusión no puede arreglarlo.

**Sensibilidad a `k`** (nDCG@10, Qdrant):

| Configuración | k = 10 | k = 30 | **k = 60** | k = 100 |
|---|---|---|---|---|
| OpenAI · `titulo` | 0,655 | 0,634 | 0,619 | 0,623 |
| OpenAI · `completo` | 0,645 | 0,663 | 0,662 | 0,662 |
| local · `titulo` | 0,634 | 0,644 | 0,644 | 0,659 |
| local · `completo` | 0,606 | 0,599 | 0,585 | 0,585 |

Ningún valor de `k` es el mejor en todas las configuraciones. Elegir uno por configuración con 8 consultas sería sobreajustar, así que se mantiene `k = 60`. Con cualquier `k` del barrido, el híbrido supera al denso y al BM25 en las 4 configuraciones.

**Latencia** de la consulta híbrida completa, con el vector ya calculado: BM25 en Python, búsqueda en el motor y fusión. Son 8 consultas × 5 repeticiones = 40 mediciones por configuración, sin calentamiento, así que las cifras son orientativas.

| Motor | BM25 (p50) | Motor (p50, 50 candidatos) | RRF (p50) | Total (p50) | Total (p95) |
|---|---|---|---|---|---|
| Qdrant | 22–47 ms | 33–46 ms | 0,2–0,3 ms | 57–89 ms | 90–211 ms |
| Chroma | 25–51 ms | 283–361 ms | 0,2–0,3 ms | 318–412 ms | 437–707 ms |

La fusión no cuesta nada medible. El BM25 en Python sobre 15.000 productos añade unos 20–50 ms por consulta: es la mayor parte del coste extra de la búsqueda híbrida en Qdrant.

## Limitaciones

- **8 consultas de desarrollo.** Las mejoras son consistentes (en las 4 configuraciones y con cualquier `k` del barrido), pero cada consulta pesa un 12,5 % de la media.
- **El BM25 no está en la base de datos.** Se calcula en Python sobre el CSV del catálogo. Por eso la búsqueda híbrida no aplica el filtro de marca ni el de productos activos, y no ve los cambios de los eventos. Queda como evaluación: la búsqueda de la aplicación (`buscar`, `resultados`) sigue siendo la densa. Para llevarla a producción, el índice léxico tendría que vivir en el motor. Qdrant lo permite con vectores dispersos y la fusión RRF de su Query API, y así los filtros y las actualizaciones se aplicarían a los dos rankings a la vez.
- **Sin juicios para la evaluación final.** Las 24 consultas de `consultas_evaluacion.csv` no tienen relevancias, así que la mejora solo se mide en desarrollo.

## Pruebas automáticas

`tests/test_hibrido.py`, 5 pruebas de la fusión sin motor ni embeddings:
- la suma de posiciones;
- un solo ranking conserva su orden;
- el desempate por el primer ranking;
- un identificador repetido cuenta una sola vez, y el corte en `top_k`;
- se rechaza `k ≤ 0`.

Se ejecutan también en GitHub Actions con los dos motores.
