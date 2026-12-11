# Pruebas con OpenAI

Proveedor principal de la entrega 1 y configuración final del sistema: embeddings de OpenAI `text-embedding-3-small` (dimensión 1536), almacenados en Qdrant. Este documento recoge, en orden, las pruebas realizadas, sus resultados y las conclusiones.

## Requisitos

- `OPENAI_API_KEY` en `.env` (ver `.env_template`).
- Coste: se paga por token enviado. Gracias a la caché, cada texto del catálogo se paga una sola vez.

## Registro de pruebas

### Prueba 1 — Validación de la clave (2026-12-10, 11:40)

Llamada con un único texto (`"taladro sin cable"`) para comprobar la clave y la caché.

- **Resultado:** OpenAI respondió `401 - Your API key has expired`. La clave disponible en ese momento había caducado.
- **Comportamiento del sistema:** el error se tradujo en `ProveedorNoDisponible: OpenAI rechaza la clave`, sin guardar nada en la caché ni generar coste. Es el tratamiento explícito de «proveedor no disponible» que pide el enunciado.
- **Acción:** generar una clave nueva y repetir la prueba.

Repetición con la clave nueva (hacia las 12:00):

- **Resultado:** vector de dimensión 1536 y norma 1,0 en una llamada.
- **Caché:** la misma consulta, pedida otra vez, no generó ninguna llamada nueva a la API.

### Prueba 2 — Ingesta del catálogo completo (2026-12-10, 12:01–12:09)

```bash
python -m aurum ingestar --proveedor openai --representaciones titulo completo
```

| Colección | Textos distintos calculados | Llamadas a la API | Tiempo de embeddings | Tiempo de ingesta | Estado final |
|---|---|---|---|---|---|
| `aurum__openai__titulo` | 14.977 | 118 | 174,3 s | 48,3 s | `green`, 15.000/15.000 indexados |
| `aurum__openai__completo` | 13.761 | 108 | 230,2 s | 22,2 s | `green`, 15.000/15.000 indexados |

Hay menos textos que productos porque algunos productos comparten título o texto: la caché calcula cada texto distinto una sola vez.

### Prueba 3 — Calidad, fidelidad ANN y latencia (2026-12-10, 12:09–12:10)

```bash
python -m aurum evaluar --proveedor openai
```

Ocho consultas de desarrollo; protocolo en [Diseño experimental](../analisis/metodologia.md).

| Sistema | nDCG@10 | Recall@10 | MRR@10 | Top-10 con juicio | Fidelidad ANN | Latencia p50 | Latencia p95 |
|---|---|---|---|---|---|---|---|
| BM25 · titulo | 0,530 | 0,196 | 0,828 | 52 % | — | — | — |
| OpenAI · titulo | 0,580 | 0,199 | 0,875 | 58 % | 1,000 | 32,5 ms | 52,2 ms |
| BM25 · completo | 0,552 | 0,187 | 0,750 | 61 % | — | — | — |
| **OpenAI · completo** | **0,625** | **0,232** | **0,875** | 61 % | 1,000 | 32,2 ms | 50,1 ms |

**Lectura de los resultados:**

- **Representación:** `completo` supera a `titulo` en nDCG@10 (+0,045) y en Recall@10 (+0,033), con el mismo MRR. Es la representación elegida para los entregables.
- **Frente al baseline:** el sistema denso supera a BM25 con las dos representaciones; la diferencia es mayor con `completo` (+0,073 de nDCG@10).
- **Fidelidad ANN:** el top-10 del HNSW coincide al 100 % con el de la búsqueda exacta en las 24 consultas (desarrollo, evaluación y filtradas). Con este tamaño de catálogo y `hnsw_ef=128`, el índice no introduce pérdidas: los errores de ranking se deben al modelo o a los datos.
- **Recall@10 bajo en todos los sistemas:** varias consultas tienen más productos relevantes juzgados que posiciones en el top-10, así que no pueden recuperarse todos.
- **Juicios incompletos:** entre el 52 % y el 61 % del top-10 tiene juicio; el resto cuenta como irrelevante, por lo que las métricas son una cota inferior.
- **Latencia:** búsqueda en Qdrant con el vector ya calculado, 5 consultas de calentamiento y 20 repeticiones de 24 consultas (480 mediciones), Qdrant en Docker Desktop sobre Windows, en el mismo equipo. Describe esta ejecución, no compara proveedores.

### Prueba 4 — Eventos de catálogo (2026-12-10, 12:13–12:15)

```bash
python -m aurum eventos --proveedor openai
```

Aplica los 24 eventos de `eventos_catalogo.csv` en orden de `sequence` sobre `aurum__openai__completo`, los vuelve a aplicar y verifica cada operación por lectura por ID y por búsqueda vectorial.

**Primer intento: dos fallos del código de verificación, no de los datos.**

1. Los eventos DELETE no traen texto, y la verificación intentaba codificar un texto vacío para comprobar que el producto borrado ya no aparece (OpenAI responde `400 - input cannot be an empty string`). Corrección: para las eliminaciones se busca con el texto que el producto tenía en el catálogo original. Además, `embeddings` rechaza ahora cualquier texto vacío con un mensaje claro.
2. La clasificación alta/actualización se hacía con el estado actual de la colección; al repetir la orden, las altas ya aplicadas pasaban por actualizaciones y el recuento esperado salía mal. Corrección: se clasifica con el catálogo original, de modo que el resultado no depende de ejecuciones anteriores.

Los eventos sí se habían aplicado (dos veces) antes del fallo, que llegó en la verificación.

**Segundo intento: correcto.**

| Comprobación | Resultado |
|---|---|
| Operaciones | 8 actualizaciones, 8 eliminaciones, 8 altas |
| Recuento | 15.000 → 15.000 tras la 1.ª ejecución → 15.000 tras la 2.ª (esperado: 15.000 − 8 + 8) |
| Idempotencia | El estado de los 24 productos afectados (versión y título) es idéntico tras la 1.ª y la 2.ª ejecución |
| Visibilidad por ID | 24/24; máximo 14 ms (actualizaciones), 20 ms (eliminaciones), 34 ms (altas) |
| Visibilidad por búsqueda | 24/24; máximo 66 ms (actualizaciones), 88 ms (eliminaciones), 78 ms (altas) |

Las escrituras se envían con `wait=True`, de modo que Qdrant confirma tras aplicarlas; los tiempos medidos son los de la propia lectura de verificación. Si una operación no fuera visible en 10 s, la orden la registraría como fallo y terminaría con error.

### Prueba 5 — Detección de duplicados (2026-12-10, 12:15–12:19)

```bash
python -m aurum duplicados --proveedor openai
```

Candidatos: los 5 productos más próximos según Qdrant para el texto de cada alta. Umbral calibrado solo con `altas_desarrollo.csv`.

**Separación en desarrollo.** Los 7 duplicados tienen un score top-1 entre 0,81 y 0,96; los 7 no duplicados, entre 0,54 y 0,66. Cualquier umbral entre 0,66 y 0,81 separa ambas clases; se elige el punto medio del intervalo de umbrales empatados, **0,7352**, que deja el máximo margen a los dos lados.

**Hallazgo 1 — DEV-DUP-001: el candidato es otra talla del mismo producto.** La nueva ficha son unas mallas NIKE Legasee en talla S. El top-1 (score 0,957) es la misma malla en talla XL (`B00MG5Q8TE`); la referencia correcta, la talla S (`B000G3T55M`), queda segunda con 0,935. Dos causas:

- **Datos:** dos productos que solo se distinguen por la talla. El embedding apenas pondera un token como «S» frente a «XL».
- **Consistencia:** la talla S es uno de los productos que actualizaron los eventos (título con «- ficha revisada» y texto ampliado). Su vector cambió y se aleja algo de la nueva ficha, que conserva el texto anterior.

Con la regla de solo score, el caso cuenta a la vez como falso positivo (señala un producto equivocado) y como falso negativo (no encuentra el duplicado real).

**Reglas comparadas** (ambas calibradas con desarrollo, mismo umbral):

| Regla | Descripción | Precision | Recall | F1 | TP / FP / FN / TN |
|---|---|---|---|---|---|
| `score` | El top-1 es duplicado si su score ≥ umbral | 0,857 | 0,857 | 0,857 | 6 / 1 / 1 / 7 |
| `score_lexico` | Igual, pero entre los candidatos que superan el umbral y están a menos de 0,03 del primero, se elige el de título más parecido (Jaccard de palabras) | 1,000 | 1,000 | 1,000 | 7 / 0 / 0 / 7 |

Valoración:

- **A favor de `score_lexico`:** responde a una debilidad conocida de los embeddings, que distinguen mal atributos exactos como tallas, números o modelos; el enunciado permite expresamente una comprobación léxica, y la base vectorial sigue generando los candidatos. Solo cambia *qué* producto se señala entre candidatos casi empatados, nunca *si* hay duplicado: el número de positivos es el mismo con las dos reglas.
- **En contra:** las diferencias léxicas que deciden son mínimas. En DEV-DUP-001 la referencia gana por 0,643 frente a 0,615 de Jaccard; en DEV-DUP-002, que la regla mantiene correcto, el producto correcto gana a otra variante por 0,840 frente a 0,833. Con 14 casos de desarrollo, la mejora se apoya en un único caso.
- **Coste de negocio:** un positivo bloquea el alta y la envía a revisión. Señalar una variante hermana (otra talla) en lugar del producto exacto sigue llevando a revisión un caso que lo merece; el coste de ese error es bajo. El error caro es el falso negativo (se publica un duplicado) o el falso positivo sobre un producto realmente nuevo (se bloquea una venta legítima), y ninguna de las dos reglas los produce en desarrollo.

**Decisión: se adopta `score_lexico`.** Motivos, por orden de peso:

1. **No puede empeorar la decisión de duplicado.** Decidir *si* un alta es duplicada depende solo del score del top-1 frente al umbral, igual que con `score`; la regla léxica solo actúa después, para elegir *cuál* de los candidatos casi empatados se señala. No añade falsos positivos sobre productos nuevos ni pierde duplicados.
2. **Corrige un tipo de error que el embedding no puede resolver por sí solo:** variantes que solo se distinguen por un atributo exacto (talla, modelo, número). Es el caso de DEV-DUP-001, y en un catálogo con miles de referencias de vendedores distintos es un patrón esperable.
3. **Su fallo es barato.** Si el desempate elige mal, señala una variante hermana y el alta va a revisión igualmente, que es lo correcto para un caso así.
4. **Está permitida y documentada:** el enunciado admite combinar el score con una comprobación léxica siempre que la base vectorial genere los candidatos, como aquí.

Limitación que se asume: la mejora se apoya en un único caso de desarrollo y en diferencias léxicas pequeñas (0,643 frente a 0,615 en DEV-DUP-001; 0,840 frente a 0,833 en DEV-DUP-002). Con más casos de desarrollo habría que revisar el `delta` y la medida léxica.

La regla se fija en `config.toml` (`[duplicados] regla = "score_lexico"`, `delta_lexico = 0.03`) y con ella se genera `resultados/resultados_duplicados.csv`.

**Hallazgo 2 (IDs de evaluación): ver más abajo.**

### Prueba 6 — Atribución de errores de ranking (2026-12-10, 12:45–12:55)

```bash
python scripts/analizar_errores.py --proveedor openai --representacion completo
```

El script muestra el nDCG@10 de cada consulta en las cuatro configuraciones y, con `openai · completo`, el top-10 con su etiqueta ESCI, si coincide con la búsqueda exacta y en qué posición exacta quedan los productos Exact que no entran en el top-10. Se ejecutó sobre la colección ya modificada por los eventos (12:13).

nDCG@10 por consulta (evaluación de las 12:10, antes de los eventos):

| Consulta | OpenAI · completo | OpenAI · titulo | BM25 · completo | BM25 · titulo |
|---|---|---|---|---|
| base tapizada 160x200 sin patas | 0,731 | 0,640 | 0,730 | 0,691 |
| botines marrones mujer tacon medio | 0,412 | 0,403 | 0,156 | 0,311 |
| convertibles 2 en 1 portátil tactil | 0,643 | 0,618 | 0,790 | 0,633 |
| cámaras bridge baratas | 0,468 | 0,461 | 0,232 | 0,157 |
| disfraz halloween talla grande hombre | 0,000 | 0,000 | 0,042 | 0,184 |
| estantes sin taladro habitacion | 0,832 | 0,767 | 0,697 | 0,568 |
| funda ipad air 4 sin tapa | 0,939 | 0,844 | 0,766 | 0,696 |
| lentejas sin gluten | 0,976 | 0,905 | 1,000 | 1,000 |

**Índice: ningún fallo atribuible.** En las 8 consultas, el top-10 del HNSW es idéntico, en el mismo orden, al de la búsqueda exacta. Todos los fallos siguientes ya están en el vecino exacto, así que su origen está en otra capa.

**Fallo 1 — Representación: restricciones de atributo ignoradas («botines marrones mujer tacon medio», nDCG 0,412).** El top-10 son botines y botas marrones de mujer, pero la consulta pide además *tacón medio*, y el embedding no distingue esa restricción: entran botines planos, de tacón alto y con plataforma. Los Exact que faltan (botines Chelsea de ante, Clarks Orinoco) están en las posiciones exactas 14 a 33, por detrás de productos parecidos sin juicio. El mismo patrón aparece en «cámaras bridge baratas» (nDCG 0,468): «cámara» arrastra cámaras de seguridad, microcámaras y webcams (posiciones 3, 5, 7 y 10), y *baratas* no puede satisfacerse porque **el catálogo no tiene precio**: es también un límite de los datos. BM25 lo hace aún peor en ambas (0,156 y 0,232).

**Fallo 2 — Datos: juicio inconsistente («disfraz halloween talla grande hombre», nDCG 0,000 en las dos configuraciones densas).** La consulta solo tiene un producto juzgado como Exact, y es una *blusa de mujer* (`B07GSVQG2R`, «Blusa Mujer Sexy… Camiseta de Otoño e Invierno»), que en búsqueda exacta queda en la posición 194. Con un único relevante, y además incoherente con la consulta, ningún sistema razonable puede puntuar. El top-10 denso sí son disfraces, aunque con fallos de representación (disfraces infantiles o de mujer pese a pedir *hombre* y *talla grande*). La métrica 0 se debe sobre todo al juicio, no al sistema.

**Fallo 3 — Datos y consistencia: altas de los eventos sin juicio.** Tras aplicar los eventos, el top-1 de cuatro consultas es un producto nuevo de `eventos_catalogo.csv`, creado a propósito para responder a esa intención:

| Consulta | Top-1 tras los eventos | Score |
|---|---|---|
| base tapizada 160x200 sin patas | `AURUM-NEW-008` «Base tapizada 160 x 200 sin patas» | 0,783 |
| cámaras bridge baratas | `AURUM-NEW-007` «Cámara bridge económica con zoom óptico de largo alcance» | 0,623 |
| estantes sin taladro habitacion | `AURUM-NEW-006` «Estantería adhesiva para dormitorio sin agujeros» | 0,562 |
| funda ipad air 4 sin tapa | `AURUM-NEW-005` «Funda trasera para iPad Air 4 con pantalla descubierta» | 0,786 |

Para una persona son resultados excelentes, pero no tienen juicio en `relevancias_desarrollo.csv`, así que las métricas los cuentan como irrelevantes. Demuestra que las altas son visibles en la búsqueda (como exige la prueba de eventos), y a la vez que **las métricas dependen del estado del catálogo**: las de la tabla anterior se midieron a las 12:10, antes de los eventos, y no son comparables con una evaluación posterior.

**Fallo 4 — Consistencia: duplicado que cambia con los eventos (DEV-DUP-001).** Descrito en la prueba 5: la referencia correcta fue modificada por un evento, su vector cambió y otra talla del mismo producto la superó.

**Resumen de la atribución:**

| Capa | Casos | Evidencia |
|---|---|---|
| Representación | botines (tacón medio), cámaras bridge (deriva hacia otras cámaras) | El vecino exacto ya es semánticamente incorrecto |
| Índice | ninguno | Top-10 HNSW = top-10 exacto en las 24 consultas |
| Datos o filtros | disfraz (juicio incoherente), cámaras (sin precio en el catálogo), altas sin juicio | Etiquetas y campos del dataset |
| Persistencia o consistencia | altas visibles tras los eventos; DEV-DUP-001 | Mismo sistema, resultado distinto según el estado leído |

**Hallazgo 2 — Los IDs de evaluación revelan la clase.** Al listar los resultados de evaluación se vio que los `incoming_id` de `altas_evaluacion.csv` tienen la forma `EVAL-DUP-00x` o `EVAL-NEW-00x`, lo que delata si cada alta es un duplicado. **Esa información no se ha usado:** el umbral, el delta y la elección de regla salen exclusivamente de `altas_desarrollo.csv`, y los resultados de evaluación se generan con la regla calibrada sin ningún ajuste posterior.

### Prueba 7 — Repetición con el orden de ejecución definitivo (2026-12-10, 13:36–13:45)

Ejecución desatendida, con la CPU libre, siguiendo las dos fases del [diseño experimental](../analisis/metodologia.md#5-orden-de-ejecución):

1. **Catálogo original** (13:36–13:40): `ingestar --recrear` (todos los vectores de la caché, sin llamadas de pago) y `evaluar`.
2. **Catálogo final** (13:44): `eventos` → `duplicados` → `resultados` para `titulo` y `completo`.

**Métricas:** idénticas a las de la prueba 3, lo que confirma que aquella evaluación también se hizo sobre el catálogo original (los eventos se aplicaron después).

| Sistema | nDCG@10 | Recall@10 | MRR@10 | Fidelidad ANN | p50 | p95 |
|---|---|---|---|---|---|---|
| OpenAI · titulo | 0,580 | 0,199 | 0,875 | 1,000 | 30,6 ms | 48,3 ms |
| OpenAI · completo | 0,625 | 0,232 | 0,875 | 1,000 | 33,7 ms | 55,6 ms |

Las latencias de esta prueba sustituyen a las de la prueba 3 en `metricas_desarrollo.json`.

**Eventos:** recuento 15.000 → 15.000 → 15.000 y 0 fallos de visibilidad en las dos representaciones. **Duplicados:** los mismos umbrales y métricas que en la prueba 5 (`completo`: 0,7352, F1 = 1,000 con `score_lexico`; `titulo`: 0,8095, F1 = 0,857 con las dos reglas; 2 de 14 marcadas en evaluación). **Filtros:** las 4 consultas, 10 resultados de la marca pedida.

Los ficheros oficiales de la raíz de `resultados/` salen de esta ejecución (configuración `openai__completo`). Las pruebas automáticas (`pytest`) se ejecutaron a continuación: 20 de 20 correctas.

*(Las pruebas siguientes se añaden a medida que se realizan.)*
