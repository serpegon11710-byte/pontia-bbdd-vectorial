# Análisis por parámetro de configuración

Efecto de cada parámetro, con el resto fijo. Los números de calidad son los de la [tabla de resultados](README.md#calidad-de-la-búsqueda). Qué es cada parámetro y dónde se fija: [Parámetros de configuración](../instalacion/README.md#parámetros-de-configuración).

## Representación textual

Qué texto se codifica (`[representacion]`):

| Representación | Texto | Hipótesis |
|---|---|---|
| `titulo` | Título y marca | Poco ruido; puede quedarse corto en consultas descriptivas o por uso |
| `completo` | Campo `text` sin HTML: título, marca, color, características y descripción | Más contexto para consultas por intención; más ruido (listas de palabras clave, textos de vendedor) |

| Proveedor | nDCG@10 `titulo` | nDCG@10 `completo` | Diferencia |
|---|---|---|---|
| OpenAI | 0,580 | 0,625 | +0,045 |
| local | 0,540 | 0,526 | −0,014 |
| BM25 (referencia) | 0,530 | 0,552 | +0,022 |

- **Con OpenAI, `completo` mejora** en nDCG y Recall, con el mismo MRR: el modelo aprovecha el contexto adicional, y frente a BM25 gana más con `completo` (+0,073) que con `titulo` (+0,050).
- **Con el modelo local, el efecto se invierte**, aunque la diferencia no es concluyente: se concentra en una sola consulta. La causa está en [Modelo local frente a cloud](local-vs-cloud.md#por-qué-completo-empeora-con-el-modelo-local).

## Índice HNSW

Con `m = 16`, `ef_construct = 128` y `ef` de búsqueda 128, el top-10 del HNSW coincide con el de la búsqueda exacta en todas las configuraciones de Qdrant y en todas menos una de Chroma (0,996). Con 15.000 vectores el índice no pierde nada, así que no se ajustaron sus parámetros: las diferencias de calidad vienen del modelo y de la representación.

El umbral de indexación de Qdrant (`indexing_threshold_kb`) sí hubo que ajustarlo: con 1.000 KB, la muestra con el modelo local quedaba en estado `green` pero sin índice, porque el umbral se aplica a cada segmento. La espera de indexación lo detectó y rechazó la colección. Con 100 KB se indexan la muestra y el catálogo.

## Regla de duplicados

Los candidatos son los 5 productos más próximos al texto del alta. Es duplicado si el score del primero supera un umbral calibrado con las altas de desarrollo. Las dos reglas (`[duplicados] regla`) difieren en *qué* producto se señala:

| Regla | Descripción | Precision | Recall | F1 | TP / FP / FN / TN |
|---|---|---|---|---|---|
| `score` | Siempre el primer candidato | 0,857 | 0,857 | 0,857 | 6 / 1 / 1 / 7 |
| `score_lexico` | Entre los candidatos que superan el umbral y están a menos de `delta_lexico` (0,03) del primero, el de título más parecido (Jaccard de palabras) | 1,000 | 1,000 | 1,000 | 7 / 0 / 0 / 7 |

Valores con OpenAI · `completo` (umbral 0,7352). Con local `titulo` y local `completo`, `score_lexico` también sube F1 a 1,000; con OpenAI · `titulo` las dos dan 0,857.

**El caso que decide, DEV-DUP-001:** la ficha nueva son unas mallas NIKE en talla S. El primer candidato (0,957) es la misma malla en talla XL; la referencia correcta, la talla S, queda segunda (0,935), porque un evento había modificado su ficha. El embedding apenas distingue «S» de «XL»; el desempate léxico, sí.

**Se elige `score_lexico`:**

1. **No puede empeorar la decisión de duplicado.** Si un alta es duplicada lo decide el score del primero frente al umbral, igual que con `score`; la regla léxica solo elige cuál de los candidatos casi empatados se señala.
2. **Corrige un error que el embedding no resuelve:** variantes que solo se distinguen por un atributo exacto (talla, modelo, número), un patrón esperable en un catálogo de miles de vendedores.
3. **Su fallo es barato:** si el desempate elige mal, señala una variante hermana y el alta va igualmente a revisión.
4. **Está permitida:** el enunciado admite combinar el score con una comprobación léxica siempre que la base vectorial genere los candidatos.

**Limitación:** la mejora se apoya en un único caso de desarrollo y en diferencias léxicas pequeñas (0,643 frente a 0,615 de Jaccard en DEV-DUP-001).

**Umbral.** Se elige el punto medio del intervalo de umbrales con mejor F1, para dejar margen a los dos lados: un falso negativo publica un duplicado (el error más caro), y un falso positivo retrasa un alta legítima hasta su revisión. Los umbrales no son trasladables entre modelos ([Modelo local frente a cloud](local-vs-cloud.md#duplicados)).

**IDs de evaluación.** Los `incoming_id` de evaluación (`EVAL-DUP-…`, `EVAL-NEW-…`) delatan la clase. No se usaron: umbral, `delta` y regla salen solo de desarrollo.

## Búsqueda híbrida

El BM25 y el denso fallan en consultas distintas: el BM25 acierta cuando la consulta repite palabras del título, y el denso cuando la relación es de significado. La búsqueda híbrida fusiona los dos rankings con **Reciprocal Rank Fusion** (RRF; Cormack, Clarke y Büttcher, 2009): cada producto suma `1 / (k + posición)` en cada ranking en el que aparece (`[hibrido]`).

| Decisión | Elección | Motivo |
|---|---|---|
| Fusión | RRF, solo con posiciones | El score de BM25 no tiene límite y el coseno va de −1 a 1: sumarlos exigiría normalizar y ponderar, y 8 consultas no bastan para ajustarlo |
| `k` | 60, el del artículo original, fijado de antemano | El barrido (10, 30, 60, 100) solo se registra como sensibilidad |
| Candidatos | 50 de cada ranking | Un producto que un sistema deja en la posición 15 puede subir si el otro también lo encuentra |
| Empates | Mejor posición alcanzada y, si persiste, el ranking denso | Resultado determinista |
| Dónde se calcula el BM25 | **En Qdrant** (`[hibrido] bm25 = "motor"`) | Ver «Dónde se calcula el BM25», más abajo |

El texto de cada producto se guarda en la colección, junto a su vector. Así, los dos rankings ven el mismo estado del catálogo, incluidos los eventos, y aplican los mismos filtros de marca y de productos activos. `buscar` y `resultados` usan la búsqueda elegida en `[busqueda] modo`.

### Dónde se calcula el BM25

Hay tres formas de hacerlo:

| Entorno | BM25 | Fusión y filtros |
|---|---|---|
| Qdrant · aplicación | Okapi BM25 en Python (k1 = 1,5, b = 0,75), sin raíz de palabras, sobre el texto guardado en la colección | Aplicación |
| Chroma · aplicación | Igual | Aplicación |
| Qdrant · integrado | Índice de texto de Qdrant con puntuación BM25 (k = 1,2, b = 0,75) y raíz de palabras en español (`idioma_motor`) | Qdrant, en una sola consulta |

Chroma no tiene la tercera opción en local ([Por motor](por-motor.md#búsqueda-híbrida-integrada-solo-en-qdrant)).

Los tres entornos cumplen el contrato: ven las altas, los cambios y las bajas, y respetan el filtro de marca en todas las configuraciones ([Pruebas funcionales](README.md#pruebas-funcionales)).

nDCG@10, con `k = 60`:

| Configuración | Densa | Qdrant · aplicación | Chroma · aplicación | **Qdrant · integrado** |
|---|---|---|---|---|
| OpenAI · `completo` | 0,625 | 0,662 | 0,662 | **0,650** |
| OpenAI · `titulo` | 0,580 | 0,625 | 0,619 | **0,648** |
| local · `completo` | 0,526 | 0,585 | 0,589 | **0,645** |
| local · `titulo` | 0,540 | 0,633 | 0,645 | **0,654** |

Latencia p50, con el vector de la consulta ya calculado:

| Configuración | Densa (Qdrant) | Qdrant · aplicación | Chroma · aplicación | **Qdrant · integrado** |
|---|---|---|---|---|
| OpenAI · `completo` | 36 ms | 61 ms | 340 ms | **35 ms** |
| OpenAI · `titulo` | 48 ms | 46 ms | 325 ms | **34 ms** |
| local · `completo` | 33 ms | 104 ms | 329 ms | **40 ms** |
| local · `titulo` | 32 ms | 45 ms | 291 ms | **33 ms** |

- **Las dos variantes en la aplicación dan la misma calidad.** Es el mismo código, así que Qdrant y Chroma solo difieren en latencia. Las pequeñas diferencias de calidad vienen de que la búsqueda de vecinos es aproximada en los dos motores.
- **La integrada iguala o supera a la de la aplicación.** Con OpenAI · `completo` empatan dentro del ruido de 8 consultas (0,650 frente a 0,662), y en las otras tres configuraciones gana la integrada. Su BM25 reduce las palabras a su raíz en español, y por sí solo supera al de la aplicación: entre 0,636 y 0,656, frente a entre 0,530 y 0,552.
- **La integrada tarda lo mismo que la densa.** Qdrant resuelve el texto, el vector y la fusión en una sola consulta. La de la aplicación hace dos búsquedas, añade el BM25 en Python y la fusión, y además construye su índice BM25 cada vez que arranca un proceso: de 2,2 a 3,5 s con `titulo` y de 9,9 a 13,4 s con `completo`, con 15.000 productos. Cuánto se puede acelerar, en [Optimización del BM25](optimizacion-bm25.md).
- **Con la integrada, el modelo y la representación apenas importan**: todas las configuraciones quedan entre 0,645 y 0,654. La densa va de 0,526 a 0,625.

**Se elige el BM25 integrado en Qdrant**: mejor o igual calidad, la latencia de la densa y un único índice que Qdrant mantiene al día para todos los procesos.

### Frente a la búsqueda densa

Consulta a consulta, con la híbrida integrada:

| Proveedor | Representación | Mejoran | Empeoran | Iguales |
|---|---|---|---|---|
| OpenAI | `titulo` | 6 | 2 | 0 |
| OpenAI | `completo` | 5 | 2 | 1 |
| local | `titulo` | 6 | 1 | 1 |
| local | `completo` | 5 | 1 | 2 |

- **«estantes sin taladro habitacion»** (local · `completo`). La densa da 0,095 y el BM25 de Qdrant 0,725, sin ningún producto en común en el top-10. La integrada sube a 0,696; la de la aplicación se quedaba en 0,394.
- **«funda ipad air 4 sin tapa» empeora** en todas las configuraciones (con OpenAI · `completo`, de 0,939 a 0,872). La densa ya acertaba, y la fusión mete productos que repiten palabras pero no son relevantes.
- **«disfraz halloween talla grande hombre» sigue en 0**: el problema es el juicio de relevancia, no el sistema.

La integrada pierde algo de MRR con OpenAI · `completo` (0,813 frente a 0,875), aunque gana en nDCG y en Recall. En las otras tres configuraciones, el MRR mejora o se mantiene.

### Sensibilidad a `k`

nDCG@10 de la híbrida integrada:

| Proveedor | Representación | k = 10 | k = 30 | **k = 60** | k = 100 |
|---|---|---|---|---|---|
| OpenAI | `titulo` | 0,661 | 0,649 | 0,648 | 0,645 |
| OpenAI | `completo` | 0,673 | 0,650 | 0,650 | 0,650 |
| local | `titulo` | 0,647 | 0,654 | 0,654 | 0,655 |
| local | `completo` | 0,616 | 0,645 | 0,645 | 0,636 |

Ningún `k` es el mejor en todas las configuraciones, y elegir uno por configuración con 8 consultas sería sobreajustar. Por eso se mantiene `k = 60`, fijado de antemano. Con cualquier `k` del barrido, la integrada supera a la densa en las cuatro configuraciones.

## Reordenación con cross-encoder

Un cross-encoder lee la consulta y el texto de cada candidato juntos y les da una puntuación de relevancia. Se probó como segunda etapa: reordena los primeros candidatos de la búsqueda y se queda con 10. Dos modelos multilingües, en CPU: `mmarco-mMiniLMv2-L12-H384-v1` (ligero, 0,1 B parámetros) y `bge-reranker-v2-m3` (fuerte, 0,6 B). Solo con la representación `completo`. Cómo se midió y todos los datos: [bitácora de la entrega 10](../desarrollo/entrega-10-reordenacion.md).

nDCG@10, reordenando 50 candidatos:

| Configuración | Búsqueda | Sin reordenar | Ligero | Fuerte |
|---|---|---|---|---|
| OpenAI (los dos motores) | densa | 0,625 | **0,688** | 0,675 |
| | híbrida · aplicación | 0,662 | 0,662 | **0,667** |
| | híbrida · integrada (Qdrant) | 0,650 | 0,660 | **0,676** |
| local, Qdrant | densa | 0,526 | 0,660 | **0,677** |
| | híbrida · aplicación | 0,585 | 0,647 | **0,663** |
| | híbrida · integrada | 0,639–0,645 | 0,647 | **0,660** |
| local, Chroma | densa | 0,526 | 0,668 | **0,686** |
| | híbrida · aplicación | 0,589 | 0,631 | **0,663** |

![Reordenación con cross-encoder](../img/comparativa_reordenacion.png)

![Latencia de la reordenación](../img/latencia_reordenacion.png)

- **Cuanto peor es la búsqueda de partida, más ayuda.** Con los embeddings locales, la densa gana entre 0,13 y 0,16; sobre la búsqueda recomendada, +0,010 con el ligero y +0,026 con el fuerte.
- **El fuerte baja el MRR@10** a 0,812 en todas las configuraciones (el ligero lo deja entre 0,875 y 0,891): mejora el top-10 en conjunto, pero a veces el primer resultado es peor.
- **La latencia lo decide:** reordenar 50 candidatos añade 14 s por consulta con el ligero y 145 s con el fuerte, igual en los dos motores. La búsqueda tarda unos 35 ms.
- **Número de candidatos.** Con 10, 20 y 50 candidatos, la nota sube y baja sin un patrón claro: sobre la híbrida integrada con OpenAI, el ligero da 0,662, 0,695 y 0,660. Con 8 consultas, elegir el mejor sería sobreajustar. La latencia solo se midió con 50: cada candidato es un par más que puntuar, así que con menos candidatos debería bajar en proporción, pero no se ha comprobado.

Por eso la configuración recomendada no reordena ([Conclusiones](../conclusiones.md#por-qué-sin-reordenación)).
