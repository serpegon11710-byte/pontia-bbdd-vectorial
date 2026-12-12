# Entrega 9: mediciones de tiempo repetidas

## Por qué

Hasta la entrega 8, cada tiempo de ingesta era una sola medición por colección. En la entrega 8, Qdrant con OpenAI tardó 91,0 s en escribir la colección «título» y 35,7 s la de «completo», con la misma dimensión y el mismo número de productos. Además, el paso completo de `ingestar` parecía ir al revés según el motor: en Qdrant, OpenAI tardaba más que el modelo local; en Chroma, menos ([observación de la entrega 8](entrega-08-hibrida-en-la-aplicacion.md#observación-sobre-los-tiempos-de-ingesta)). Con una sola medición no se puede distinguir una diferencia real del ruido del equipo.

Las latencias de búsqueda no entran en esta entrega: ya se miden muchas veces (80 mediciones, con p50 y p95).

## Qué se mide

`scripts/experimentos/medir_tiempos.py` repite la ingesta desde cero (`ingestar --recrear`) 5 veces por motor y proveedor, con las dos representaciones en cada ejecución. Los embeddings salen de la caché.

| Medida | Qué incluye |
|---|---|
| `segundos_embeddings` | Leer los vectores de la caché |
| `segundos_crear_coleccion` | Borrar la colección y crearla de nuevo, con sus índices (nueva en esta entrega) |
| `segundos_ingesta` | Escribir los productos en el motor, por lotes |
| `segundos_indexacion` | Esperar a que el motor termine de indexar (nueva en esta entrega: antes no se guardaba) |
| `segundos_bm25_aplicacion` | Leer la colección y construir el índice BM25 de la aplicación |
| `segundos_proceso` | El proceso `ingestar` completo, con las dos representaciones |
| `segundos_resto` | El proceso menos las medidas de sus dos colecciones: arranque de Python, importaciones, carga del modelo y lectura del catálogo |

Dentro de una ejecución, `ingestar` procesa las representaciones una detrás de otra. El orden se alterna entre repeticiones: «título» y «completo» en las impares, «completo» y «título» en las pares. Así se separa el efecto de la representación del efecto de ir primero.

Cada medida se resume con su media, mínimo, máximo y desviación típica. Dos tiempos se consideran distintos solo si sus rangos (mínimo a máximo) no se solapan.

**Las pruebas no se hicieron en un sistema dedicado.** El equipo de desarrollo siguió haciendo otras tareas durante la medición, y no se registró su carga. Puede haber ligeras diferencias entre mediciones: las cifras son aproximadas, afectadas por cargas ajenas a la investigación. Por eso se dan con su rango y no solo con la media.

La calidad (nDCG, recall, MRR) no se repite: con los mismos vectores y la misma búsqueda no debería cambiar. Se comprueba una vez, comparando las métricas de la entrega 8 con las de una evaluación después de reingestar.

## Resultados

5 repeticiones de las 8 configuraciones, del 2026-12-11 a las 15:21 al mismo día a las 16:37. Los 40 resultados leyeron los vectores de la caché: ninguna llamada a la API. Datos completos en `resultados/experimentos/tiempos_ingesta.json`.

Formato de las tablas: media (mínimo–máximo), en segundos.

![Tiempos de ingesta repetidos](../img/tiempos_ingesta.png)

### Escritura e indexación de cada colección

| Escritura en el motor | OpenAI · título | OpenAI · completo | Local · título | Local · completo |
|---|---|---|---|---|
| Qdrant | 57,5 (33,6–69,9) | 64,6 (44,7–97,3) | 14,0 (10,7–15,8) | 33,9 (18,3–83,2) |
| Chroma | 69,1 (54,4–102,3) | 87,1 (55,5–130,4) | 54,1 (47,5–67,3) | 72,0 (52,2–89,3) |

| Espera de indexación | OpenAI · título | OpenAI · completo | Local · título | Local · completo |
|---|---|---|---|---|
| Qdrant | 9,0 (6,2–17,3) | 13,2 (8,2–26,7) | 8,9 (6,2–17,3) | 14,1 (12,3–19,0) |
| Chroma | 0,1 (0,1–0,1) | 0,2 (0,1–0,2) | 0,1 (0,1–0,2) | 0,2 (0,1–0,3) |

- **Qdrant escribe los vectores del modelo local más deprisa que los de OpenAI** con «título»: 14,0 s frente a 57,5 s, sin solaparse los rangos. Son vectores cuatro veces más pequeños (384 frente a 1.536 dimensiones). Con «completo» los rangos se solapan.
- **En Chroma no hay una diferencia clara entre modelos:** los rangos se solapan en las dos representaciones.
- **Qdrant indexa después de escribir** (9 a 14 s de media); **Chroma devuelve la escritura con la colección ya lista** (0,1 a 0,3 s de espera). Sumando escritura e indexación, los dos motores quedan en rangos solapados con OpenAI: por ejemplo, con «completo», 78 s de media en Qdrant y 87 s en Chroma.
- **«Título» y «completo» solo se distinguen en Qdrant con el modelo local** (14,0 s frente a 33,9 s; rangos 10,7–15,8 y 18,3–83,2). En las otras tres configuraciones sus rangos de escritura se solapan. Los 91,0 s de «título» frente a 35,7 s de «completo» de la entrega 8 (Qdrant, OpenAI) eran ruido de una sola medición: ahora, 57,5 s y 64,6 s con rangos solapados.

### El proceso completo y el tiempo fuera de las medidas

| `ingestar` (dos colecciones) | OpenAI | Local |
|---|---|---|
| Qdrant · proceso completo | 186,6 (141,2–263,9) | 180,4 (123,9–309,8) |
| Chroma · proceso completo | 199,0 (147,9–232,8) | 233,0 (202,5–274,4) |
| Qdrant · resto | 14,8 (10,6–23,8) | 87,0 (55,3–121,8) |
| Chroma · resto | 15,2 (14,0–16,3) | 85,6 (65,6–126,5) |

El «resto» es el tiempo del proceso que no está en las medidas de sus dos colecciones: arranque de Python, importaciones, carga del modelo y lectura del catálogo.

- **El proceso con el modelo local tarda unos 70 s más fuera de las medidas,** en los dos motores, sin solaparse los rangos con OpenAI. Lo único que cambia entre los dos procesos es el proveedor de embeddings, así que se atribuye a cargar el modelo local (torch y sentence-transformers), aunque los vectores salgan de la caché. La carga no se midió por separado.
- **Esto explica la «inversión» de la entrega 8.** En Qdrant, el modelo local ahorra en la escritura de las dos colecciones unos 74 s de media, lo mismo que cuesta cargarlo: los dos procesos tardan casi lo mismo. En Chroma, el ahorro en la escritura es menor, unos 30 s, y no compensa la carga: el proceso local tarda más. Aun así, los rangos de los procesos completos se solapan en los dos motores: con 5 repeticiones, la diferencia entre procesos no es concluyente; la de sus componentes, sí.

### Efecto del orden

Comparando la escritura de cada colección cuando fue la primera de su ejecución y cuando fue la segunda, los rangos no se solapan en tres de las ocho configuraciones, y no siempre en el mismo sentido:

| Configuración | Primera | Segunda |
|---|---|---|
| Qdrant · OpenAI · completo | 90,5 (83,6–97,3), 2 veces | 47,3 (44,7–52,1), 3 veces |
| Qdrant · local · título | 13,0 (10,7–15,1), 3 veces | 15,6 (15,3–15,8), 2 veces |
| Chroma · local · título | 58,0 (52,8–67,3), 3 veces | 48,3 (47,5–49,0), 2 veces |

En las otras cinco se solapan. Con 2 o 3 mediciones por lado y sentidos contrarios, no hay un efecto del orden demostrado: alternar el orden era necesario para no confundirlo con la representación, pero no aparece un patrón.

### Índice BM25 de la aplicación

Construirlo (leer la colección e indexar) tarda de media entre 3 y 7 s con «título» y entre 16 y 23 s con «completo», según la configuración; con rangos amplios (hasta 46 s en una medición). Es un coste de la primera búsqueda híbrida con el BM25 en la aplicación, no de cada búsqueda.

### Calidad

Después de las 5 reingestas, `evaluar` se repitió en los dos motores con los dos proveedores y se comparó con lo guardado en la entrega 8. En las 10 evaluaciones (8 densas y las 2 del BM25 de referencia), nDCG@10, Recall@10 y MRR@10 son idénticos, y ninguna consulta cambia su top-10. La fidelidad ANN tampoco cambia: 1,0, salvo Chroma · local · completo, que repite su 0,996.

Recrear la colección no altera los resultados: la calidad depende de los vectores y la búsqueda, no de cada ingesta. La comprobación cubre la búsqueda densa; las híbridas no se volvieron a evaluar.

Las evaluaciones nuevas no se versionan: sus latencias son de otra sesión, y los resultados de la entrega 8 siguen siendo la referencia.

## Cuándo hay que rehacer las mediciones de ingesta

Esta medición es la **base**. Después no se repite todo cada vez: solo lo que cambia lo que se mide.

| Cambio | Qué se vuelve a medir |
|---|---|
| Motor nuevo, o versión nueva de un motor | Las configuraciones de ese motor, con 5 repeticiones, más la referencia |
| Modelo de embeddings nuevo, o dimensión distinta | Las configuraciones de ese modelo en todos los motores, más la referencia |
| Cambio en la ingesta: lo que se guarda en el motor, índices nuevos, tamaño de lote, espera de indexación | Todas las configuraciones, porque cambia lo que se mide en todas (fue el caso de la entrega 8) |
| Representación nueva del texto | Las configuraciones con esa representación, más la referencia |
| Equipo distinto, o Docker y servidores reconfigurados | Todo |
| Cambios que no tocan la ingesta: evaluación, documentación, búsqueda | Nada |

**Configuración de referencia:** Qdrant · OpenAI · completo. Se mide junto a cualquier medición parcial, para comprobar que el equipo está en las mismas condiciones que en la base:
- Si su media cae dentro del rango de la base, las mediciones antiguas siguen valiendo y se comparan con las nuevas.
- Si no, el equipo ha cambiado: se vuelve a medir todo, o se señala en el análisis que las cifras no son comparables.

Para una medición parcial: `python scripts/experimentos/medir_tiempos.py --motores <motor> --proveedores <proveedor>`, y otra con `--motores qdrant --proveedores openai` para la referencia.
