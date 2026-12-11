# Análisis por motor: Qdrant y Chroma

Se compararon dos bases de datos vectoriales con **los mismos vectores** (de la caché de embeddings) y **los mismos parámetros de HNSW** (`m = 16`, `ef_construct = 128`, `ef` de búsqueda 128, métrica coseno). Así, las diferencias de calidad solo pueden venir del índice o de cómo cada motor aplica los filtros, y las de tiempo, del motor y de su cliente.

| Motor | Versión | Instalación |
|---|---|---|
| Qdrant | v1.20.3, SDK `qdrant-client` | [Instalar Qdrant](../instalacion/qdrant.md) |
| Chroma | 1.5.9, cliente HTTP `chromadb-client` | [Instalar Chroma](../instalacion/chroma.md) |

Los dos corren como servidor en Docker y se consultan por HTTP desde el mismo equipo. La aplicación no sabe qué motor usa: las órdenes trabajan con una interfaz común (`aurum/motores.py`), así que el protocolo es el mismo código en los dos.

## Cómo se adaptó Chroma

Algunas operaciones de Qdrant no tienen equivalente directo en Chroma:

| Aspecto | Qdrant | Chroma |
|---|---|---|
| Score | Similitud coseno | Devuelve una distancia; se convierte a `1 − distancia` para que los umbrales de duplicados sean comparables |
| Valores ausentes | `null` en la payload | Chroma no admite nulos en los metadatos: no se guardan, y al leer vuelven como `None` |
| Filtro de marca y de activos | Condición de payload dentro de la consulta | Filtro `where` dentro de la consulta |
| Búsqueda exacta (oráculo de fidelidad) | `exact=True` | Similitud coseno en Python sobre todos los vectores de la colección, con el mismo filtro |
| Espera tras la ingesta | Estado `green` y todos los vectores indexados | Hasta que el recuento coincide (no expone un estado de indexación) |

## Calidad

Idéntica: nDCG@10, Recall@10 y MRR@10 coinciden en los dos motores en las 4 combinaciones de proveedor y representación ([tabla de resultados](README.md#calidad-de-la-búsqueda)).

| Proveedor | Representación | Fidelidad Qdrant | Fidelidad Chroma |
|---|---|---|---|
| OpenAI | `titulo` | 1,000 | 1,000 |
| OpenAI | `completo` | 1,000 | 1,000 |
| local | `titulo` | 1,000 | 1,000 |
| local | `completo` | 1,000 | 0,996 |

La fidelidad es el solape medio del top-10 del HNSW con el de la búsqueda exacta, en las 24 consultas. La única diferencia, en Chroma con local · `completo`, no cambia las métricas de calidad.

En la búsqueda híbrida, Chroma da 0,645 y 0,589 de nDCG con el modelo local (`titulo` y `completo`), frente a 0,644 y 0,585 en Qdrant. Como el top-10 denso coincide, la diferencia solo puede venir de los candidatos entre las posiciones 11 y 50.

## Latencia

`scripts/medir_latencia.py` mide los dos motores en la misma sesión: las 24 consultas, 20 repeticiones alternando qué motor va primero, los mismos vectores de consulta y 5 búsquedas de calentamiento por motor (480 mediciones por motor y configuración). Mide una llamada de búsqueda desde Python, sin calcular el vector de la consulta.

| Proveedor | Representación | Qdrant p50 | Qdrant p95 | Chroma p50 | Chroma p95 |
|---|---|---|---|---|---|
| OpenAI | `titulo` | 34,0 ms | 55,6 ms | 246,6 ms | 384,3 ms |
| OpenAI | `completo` | 31,8 ms | 54,9 ms | 239,3 ms | 347,1 ms |
| local | `titulo` | 30,1 ms | 50,7 ms | 236,4 ms | 347,8 ms |
| local | `completo` | 31,7 ms | 51,2 ms | 241,1 ms | 389,1 ms |

![Latencia de la búsqueda por configuración y motor](../img/comparativa_latencia.png)

Chroma tarda unas 7 veces más que Qdrant en todas las configuraciones. La latencia apenas depende de la dimensión del vector (1.536 con OpenAI, 384 con el modelo local).

En la búsqueda híbrida (50 candidatos, BM25 en Python y fusión RRF), el total por consulta es de 57–89 ms (p50) en Qdrant y de 318–412 ms en Chroma; la diferencia es la de la búsqueda en el motor.

## Eventos, filtros y duplicados

Sin diferencias: en los dos motores, los 24 eventos aplicados dos veces dejan el recuento en 15.000 sin fallos de visibilidad; las 4 consultas filtradas devuelven 10 resultados de la marca pedida; y la calibración de duplicados lleva a los mismos umbrales (iguales hasta la sexta cifra decimal) y a las mismas decisiones.

## Operación

| Aspecto | Qdrant | Chroma |
|---|---|---|
| Imagen del servidor | 286 MB | 826 MB |
| Estado de indexación | Expuesto (`green`, vectores indexados) | No expuesto |
| Búsqueda exacta integrada | Sí | No |

## Resultado

Con los mismos vectores y el mismo índice, los dos motores dan la misma calidad, aplican igual los filtros y los eventos, y llevan a las mismas decisiones de duplicados. **Qdrant es unas 7 veces más rápido**, su imagen es casi 3 veces menor y expone el estado del índice, lo que permite verificar la ingesta antes de aceptar consultas. Es el motor de la configuración recomendada.
