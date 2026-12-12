# Entrega 10: reordenación con cross-encoder

## Por qué

Las búsquedas de las entregas anteriores puntúan cada producto por separado: la densa compara el vector de la consulta con el del producto, y el BM25 cuenta palabras. Un cross-encoder lee la consulta y el texto del producto juntos y da una puntuación de relevancia. Suele ser más preciso, pero es mucho más caro: no se puede aplicar a todo el catálogo. Por eso se usa como segunda etapa, reordenando solo los primeros candidatos de una búsqueda.

La pregunta de esta entrega: ¿mejora la reordenación la calidad lo bastante para compensar lo que añade a la latencia?

## Qué se compara

| Dimensión | Valores |
|---|---|
| Modelo | `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (ligero) y `BAAI/bge-reranker-v2-m3` (fuerte). Los dos son multilingües y se ejecutan en local, en CPU |
| Búsqueda de base | Todas las de cada motor. Qdrant: densa, híbrida en la aplicación e híbrida integrada. Chroma: densa e híbrida en la aplicación |
| Candidatos reordenados | 10, 20 y 50. Con 10 solo cambia el orden dentro del top-10: el Recall@10 no puede subir |
| Configuración | 4: 2 motores × 2 modelos de embeddings, con la representación `completo`. La representación `titulo` queda fuera: las entregas anteriores ya mostraron que es peor, y el cross-encoder necesita texto que leer |

Los dos modelos, según su ficha en Hugging Face:

| | Ligero | Fuerte |
|---|---|---|
| Modelo | `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` | `BAAI/bge-reranker-v2-m3` |
| Tamaño | 0,1 B parámetros; pesos de 471 MB | 0,6 B parámetros; pesos de 2,27 GB |
| Base | MiniLMv2 multilingüe, destilado de XLM-R Large | bge-m3 |
| Entrenamiento | mMARCO: MS MARCO traducido a máquina a 14 idiomas | Multilingüe |
| Licencia | Apache 2.0 | Apache 2.0 |

Ninguna de las dos fichas nombra el español de forma explícita.

El texto que lee el cross-encoder es el de la representación de la colección, el mismo que el motor guarda para el BM25.

## Qué se mide

- **Calidad:** nDCG@10, Recall@10 y MRR@10 de cada búsqueda de base y de la misma búsqueda reordenada con cada modelo; consultas que mejoran, empeoran o quedan igual.
- **Latencia:** lo que añade la reordenación por consulta (p50 y p95), con el modelo ya cargado y los candidatos ya recuperados. Aparte, el tiempo de carga de cada modelo.

### Cómo se mide

- **Puntuaciones reutilizadas en la calidad.** Un mismo candidato aparece en varias búsquedas de base y en los tres tamaños de lista (10, 20 y 50). Cada par (consulta, texto) se puntúa una sola vez por ejecución y se reutiliza. El resultado es el mismo: el cross-encoder es determinista.
- **Latencia solo sobre la búsqueda densa.** El coste de reordenar depende del modelo, del número de candidatos y de la longitud de sus textos, no de la búsqueda que los trajo. Se mide sobre los 50 candidatos de la densa, sin reutilizar puntuaciones: con el modelo ligero, 2 repeticiones de las 8 consultas; con el fuerte, 1 repetición y solo con OpenAI en los dos motores.
- **Velocidad medida antes de planificar.** Con 50 pares reales (1.373 caracteres de media por texto), en este equipo (8 núcleos, 4 hilos de torch): el modelo ligero tarda 0,5 s por par y el fuerte 4,4 s por par, unas 9 veces más.
- **Resultados guardados por partes.** Cada ejecución guarda su JSON después de cada modelo y búsqueda, y la siguiente completa lo que ya hay si la configuración es la misma (`--modelos`, `--busquedas`). Ver «Incidencias de la ejecución».

## Límites

- Solo 8 consultas de desarrollo tienen juicios: una sola consulta mueve la media.
- Los modelos se entrenaron con pasajes web (MS MARCO y derivados), no con catálogos de productos.
- Las latencias son las de este equipo, en CPU y sin GPU. **Las pruebas no se hicieron en un sistema dedicado:** puede haber ligeras diferencias por cargas ajenas a la investigación.

## Incidencias de la ejecución

- **Primera tanda, cortada por tiempo.** Al principio se lanzó cada configuración con los dos modelos en un solo proceso, con un límite de 90 minutos y sin medir antes la velocidad del modelo fuerte. El ligero terminaba en unos 10 o 20 minutos, pero el fuerte no cabía. Como el JSON solo se escribía al final, el corte lo perdía todo. Se cambió el programa para guardar por partes y se midió la velocidad de los dos modelos antes de seguir.
- **Procesos que siguieron tras el corte.** El corte por tiempo detenía el proceso que lanzaba la evaluación, pero no el de Python, que siguió hasta el final y escribió sus resultados. Mientras tanto compitió por la CPU con las mediciones siguientes. Sus datos de calidad son válidos, porque el cross-encoder es determinista, pero las latencias medidas en ese intervalo no, y se repitieron: Qdrant local desde cero y la latencia del modelo ligero en Qdrant · OpenAI.
- **Reinicio del equipo.** A las 00:15 del 12 de diciembre, Windows Update reinició el equipo para instalar las actualizaciones acumulativas de diciembre. No había ninguna evaluación en curso y no se perdió nada.

## Resultados

Del 11 al 12 de diciembre de 2026. Datos completos en `resultados/experimentos/reordenacion__*.json`.

### Calidad

nDCG@10 sobre las 8 consultas de desarrollo, reordenando los 50 primeros candidatos:

| Configuración | Búsqueda | Sin reordenar | Ligero | Fuerte |
|---|---|---|---|---|
| Qdrant · OpenAI | densa | 0,625 | **0,688** | 0,675 |
| | híbrida · aplicación | 0,662 | 0,662 | **0,667** |
| | híbrida · integrada | 0,650 | 0,660 | **0,676** |
| Chroma · OpenAI | densa | 0,625 | **0,688** | 0,675 |
| | híbrida · aplicación | 0,662 | 0,662 | **0,667** |
| Qdrant · local | densa | 0,526 | 0,660 | **0,677** |
| | híbrida · aplicación | 0,585 | 0,647 | **0,663** |
| | híbrida · integrada | 0,639–0,645 | 0,647 | **0,660** |
| Chroma · local | densa | 0,526 | 0,668 | **0,686** |
| | híbrida · aplicación | 0,589 | 0,631 | **0,663** |

![Reordenación con cross-encoder](../img/comparativa_reordenacion.png)

- **La reordenación ayuda más cuanto peor es la búsqueda de partida.** Con los embeddings locales, la densa sube de 0,526 a 0,66–0,69 y supera a OpenAI sin reordenar. Sobre la configuración recomendada (Qdrant · OpenAI · híbrida integrada), la mejora es pequeña: +0,010 con el ligero y +0,026 con el fuerte.
- **El fuerte da mejor nDCG casi siempre, pero peor MRR@10:** 0,812 en todas las configuraciones, frente a 0,875–0,891 con el ligero. Ordena mejor el conjunto del top-10, pero a veces el primer resultado es peor.
- **Con OpenAI, los dos motores dan exactamente lo mismo,** porque recuperan los mismos candidatos. Con el modelo local hay pequeñas diferencias, propias de la búsqueda aproximada de cada motor.
- **En Qdrant local, la base de la híbrida integrada varió entre ejecuciones** (0,645 y 0,639), con el mismo código y los mismos datos; con OpenAI dio 0,650 siempre. En esa configuración, las diferencias de menos de una centésima no son significativas.

### Latencia

Lo que añade la reordenación de 50 candidatos por consulta, en CPU, con el modelo ya cargado (búsqueda densa, OpenAI):

| Modelo | Qdrant p50 (p95) | Chroma p50 (p95) | Carga del modelo |
|---|---|---|---|
| Ligero | 13,9 s (16,1 s) | 13,7 s (16,0 s) | 5–23 s |
| Fuerte | 144,8 s (173,6 s) | 145,0 s (167,8 s) | 8–112 s |

![Latencia de la reordenación](../img/latencia_reordenacion.png)

La latencia depende del modelo, no del motor: es la misma en los dos. El fuerte es unas 10 veces más lento que el ligero, como anticipaba la medida de velocidad (0,5 frente a 4,4 s por par). La carga del modelo varía mucho según si sus ficheros estaban ya en la caché de disco del sistema. Las dos latencias del ligero se repitieron de madrugada, sin otros procesos; las primeras medidas (48 s y 23 s) estaban afectadas por la carga del equipo.

## Decisión

**La configuración recomendada no cambia: sin reordenación** (`[reordenacion] activa = false`).

- La mejora sobre la búsqueda recomendada es pequeña (+0,010 con el ligero, +0,026 con el fuerte) y, con 8 consultas, no se distingue de la variación entre consultas.
- El coste no es asumible en CPU para una búsqueda interactiva: la búsqueda tarda milisegundos, y la reordenación le añade 14 segundos con el ligero y dos minutos y medio con el fuerte.
- El fuerte, además, empeora el MRR@10.

Donde sí compensaría es con una búsqueda de partida floja: con los embeddings locales, la reordenación recupera más de lo que separa al modelo local de OpenAI. Si se quisiera prescindir de la API de OpenAI, la combinación del modelo local con reordenación sería la opción a estudiar, con un equipo con GPU (no medido aquí) o con menos candidatos. La reordenación queda disponible en `buscar --reordenar`.
