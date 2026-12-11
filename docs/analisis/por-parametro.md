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

**Resultados** ([tabla](README.md#calidad-de-la-búsqueda)): la fusión mejora a los dos sistemas en las 4 configuraciones en nDCG y en Recall, y en MRR mejora o empata. La mayor ganancia es la del modelo local con `titulo` (de 0,540 a 0,644), que con la fusión supera al denso de OpenAI · `completo` (0,625). El mejor valor es OpenAI · `completo` híbrido, con 0,662.

Consulta a consulta, frente al denso (Qdrant):

| Proveedor | Representación | Mejoran | Empeoran | Iguales |
|---|---|---|---|---|
| OpenAI | `titulo` | 5 | 3 | 0 |
| OpenAI | `completo` | 5 | 2 | 1 |
| local | `titulo` | 6 | 1 | 1 |
| local | `completo` | 5 | 1 | 2 |

- «estantes sin taladro habitacion» (local · `completo`): denso 0,095 y BM25 0,697, sin ningún producto en común en el top-10; la fusión sube a 0,394.
- «funda ipad air 4 sin tapa» empeora en las 4 configuraciones (con OpenAI · `completo`, de 0,939 a 0,874): el denso ya acertaba y la fusión mete productos que repiten palabras pero no son relevantes.
- «disfraz halloween talla grande hombre» sigue por debajo de 0,2: el problema es el juicio de relevancia, no el sistema.

Sensibilidad a `k` (nDCG@10, Qdrant):

| Proveedor | Representación | k = 10 | k = 30 | **k = 60** | k = 100 |
|---|---|---|---|---|---|
| OpenAI | `titulo` | 0,655 | 0,634 | 0,619 | 0,623 |
| OpenAI | `completo` | 0,645 | 0,663 | 0,662 | 0,662 |
| local | `titulo` | 0,634 | 0,644 | 0,644 | 0,659 |
| local | `completo` | 0,606 | 0,599 | 0,585 | 0,585 |

Ningún `k` es el mejor en todas las configuraciones; elegir uno por configuración con 8 consultas sería sobreajustar. Con cualquier `k` del barrido, el híbrido supera al denso y al BM25 en las 4.

**Coste:** la fusión no cuesta nada medible (0,2–0,3 ms). El BM25 en Python sobre 15.000 productos añade unos 20–50 ms por consulta.

### Por qué no se recomienda todavía

Aunque mide mejor, la configuración recomendada usa la búsqueda densa ([Conclusiones](../conclusiones.md)). La búsqueda híbrida, tal como está hoy, no cumple el contrato del sistema:

1. **El BM25 no está en la base de datos.** Se calcula en Python sobre el CSV del catálogo inicial. No ve los eventos: podría devolver productos dados de baja y no encontraría las altas. El enunciado exige que una baja deje de ser visible.
2. **No aplica los filtros.** El filtro de marca y el de productos activos los aplica el motor a su ranking, pero no al de BM25: una consulta filtrada podría devolver productos de otra marca.
3. **Solo existe como evaluación.** La orden `hibrido` mide sobre el catálogo inicial; `buscar` y `resultados`, que generan los ficheros de la entrega, usan la búsqueda densa.
4. **La mejora se mide con 8 consultas**, cada una el 12,5 % de la media. Es consistente (4 configuraciones y cualquier `k`), pero pequeña en valor absoluto con OpenAI · `completo` (+0,037).

Para recomendarla, los dos rankings tienen que ver el mismo estado del catálogo y aplicar los mismos filtros, y la aplicación tiene que poder usarla al buscar y al generar los resultados. Esa adaptación está prevista en la [entrega 8](../desarrollo/README.md#entregas), que pasará a recomendarla.
