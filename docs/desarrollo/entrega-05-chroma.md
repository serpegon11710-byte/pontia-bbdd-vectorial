# Chroma como segundo motor y comparación de 8 configuraciones

Corresponde a la entrega 5. El objetivo es comparar **dos bases de datos vectoriales con los mismos vectores**: Qdrant (el motor de las entregas 1 a 4) y Chroma, repitiendo en Chroma el mismo protocolo que en Qdrant ([Diseño experimental](../analisis/metodologia.md)). Con los dos proveedores de embeddings y las dos representaciones textuales, son 8 configuraciones.

Como los vectores salen de la misma caché, las diferencias de calidad entre motores solo pueden venir del índice o de cómo cada motor aplica los filtros; las de tiempo, del motor y de su cliente.

## Decisiones

| Decisión | Elección | Motivo |
|---|---|---|
| Cómo se ejecuta Chroma | Servidor en Docker (`chromadb/chroma:1.5.9`), servicio `chroma` de `docker-compose.yml`, puerto 8000 | Igual que Qdrant: los dos motores se miden en igualdad de condiciones (HTTP local) y la aplicación no cambia según el motor. El modo embebido daría latencias no comparables |
| Cliente | `chromadb-client` 1.5.9, la misma versión que el servidor | Cliente HTTP ligero: no instala el motor embebido ni sus dependencias |
| Interfaz | `aurum/motores.py`: un `Motor` con las operaciones que usan las órdenes (crear, ingestar, esperar, contar, leer, upsert, borrar, buscar, limpiar). `MotorQdrant` delega en el código de las entregas anteriores; `MotorChroma` es el adaptador nuevo | Las órdenes no saben qué motor usan: el protocolo es el mismo código en los dos |
| Elección del motor | Opción `--motor qdrant\|chroma`, variable `AURUM_MOTOR` y `[motor] por_defecto` en `config.toml` (`qdrant`) | Mismo mecanismo que el proveedor de embeddings (entrega 2) |
| Índice | HNSW coseno con los mismos parámetros que Qdrant: `max_neighbors = 16` (`m`), `ef_construction = 128`, `ef_search = 128` | La comparación debe ser del motor, no del ajuste del índice |
| Score | `1 − distancia coseno` de Chroma | Chroma devuelve una distancia; se convierte a la misma similitud que el score de Qdrant (más alto = más parecido), para que los umbrales de duplicados sean comparables |
| Valores ausentes | No se guardan en los metadatos de Chroma; al leer, las claves ausentes vuelven como `None` | Chroma no admite valores nulos en los metadatos. El resto del sistema ve la misma payload que con Qdrant, nunca `"nan"` ni `""` |
| Filtro de marca | Filtro `where` de Chroma (`brand` y `active = true`) dentro de la consulta | Igual que en Qdrant: el filtro forma parte de la búsqueda, no es un filtrado posterior |
| Búsqueda exacta (oráculo) | Similitud coseno en Python con todos los vectores de la colección, leídos por páginas de 1.000 y guardados en memoria mientras no haya escrituras | Chroma no tiene un equivalente de `exact=True`. Se aplica el mismo filtro que en la búsqueda aproximada |
| Espera tras la ingesta | Hasta que el recuento coincide con el esperado | Chroma no expone un estado de indexación como el `green` de Qdrant |
| Escrituras | `upsert` y `delete` por `record_id` | No hay equivalente de `wait=True`: la verificación de los eventos repite las lecturas hasta 10 s, como con Qdrant |
| Nombres de los resultados | Los de Qdrant no cambian; los de Chroma llevan el prefijo `chroma__` | Los ficheros de las entregas anteriores siguen siendo válidos, y Chroma nunca sustituye a los resultados oficiales |
| Pruebas automáticas | El motor seleccionado (`AURUM_MOTOR` o `config.toml`) tiene que responder: si no, sus pruebas terminan en error. Si el que no responde es el otro motor, sus pruebas se saltan. En GitHub Actions se ejecutan una vez con cada motor seleccionado | Un motor caído no puede dar un resultado correcto sin haber probado nada ([Integración continua](entrega-04-integracion-continua.md)) |

## Uso

```bash
docker compose up -d                       # Qdrant y Chroma
python -m aurum ingestar --motor chroma --representaciones titulo completo
python -m aurum evaluar  --motor chroma --representaciones titulo completo
python -m aurum eventos     --motor chroma --representacion completo
python -m aurum duplicados  --motor chroma --representacion completo
python -m aurum resultados  --motor chroma --representacion completo

python scripts/experimentos/medir_latencia.py                      # latencia de los dos motores en la misma sesión
uv run --with matplotlib python scripts/graficas_comparativa.py    # gráficas de las 8 configuraciones
```

## Pruebas del adaptador (2026-12-10)

**Prueba de humo**, con una colección temporal de 20 productos y vectores falsos de 16 dimensiones:

| Comprobación | Resultado |
|---|---|
| Recuento tras dos ingestas iguales | 20 (idempotente) |
| Lectura por ID | Payload completa; `color` ausente vuelve como `None` |
| Búsqueda con el vector de un producto | El propio producto primero, con score 1,0 |
| Búsqueda aproximada frente a exacta (top-5, y top-10 con filtro) | Mismo orden y mismos scores |
| Filtro de marca `NIKE` | 7 resultados, todos de NIKE |
| Filtro de una marca inexistente | Lista vacía |
| Actualización (`upsert` con título y versión nuevos) | Lectura con los valores nuevos; recuento sin cambios (20) |
| Borrado | Lectura vacía, recuento 19 y el producto deja de aparecer en la búsqueda |
| Limpieza sin `--confirmar` | No borra nada |

**Pruebas automáticas:** 40 en total. Son las 24 anteriores, más 11 de Chroma en `tests/test_chroma.py` (las mismas comprobaciones que `tests/test_qdrant.py`, más la de ausentes como `None` y la de búsqueda exacta) y 5 de configuración en `tests/test_config.py` (`AURUM_MOTOR` y `CHROMA_URL`).

## Resultados del protocolo en Chroma (2026-12-10)

El protocolo completo se ejecutó en Chroma con las 4 combinaciones de proveedor y representación, sin ningún paso fallido.

**Ingesta.** Los 15.000 productos de cada colección se cargaron desde la caché de embeddings: 0 llamadas a la API de OpenAI en las 4 ingestas (campo `llamadas_api` de `ingesta__chroma__*.json`). Recuento final de las 4 colecciones: 15.000.

**Calidad y fidelidad del índice** (8 consultas de desarrollo; fidelidad = solape medio del top-10 de HNSW con la búsqueda exacta):

| Configuración | nDCG@10 | Recall@10 | MRR@10 | Fidelidad Qdrant | Fidelidad Chroma |
|---|---|---|---|---|---|
| OpenAI · `titulo` | 0,580 | 0,199 | 0,875 | 1,000 | 1,000 |
| OpenAI · `completo` | 0,625 | 0,232 | 0,875 | 1,000 | 1,000 |
| local · `titulo` | 0,540 | 0,199 | 0,646 | 1,000 | 1,000 |
| local · `completo` | 0,526 | 0,207 | 0,719 | 1,000 | 0,996 |

nDCG@10, Recall@10 y MRR@10 son **idénticos en los dos motores** en las 4 configuraciones. La única diferencia es la fidelidad de Chroma en local · `completo`: su top-10 aproximado no coincide del todo con el exacto en alguna consulta, sin que cambien las métricas de calidad.

![nDCG@10 por configuración y motor](../img/comparativa_ndcg.png)

**Eventos.** En las 4 colecciones de Chroma, aplicar dos veces los 24 eventos del catálogo deja el recuento en 15.000 (idempotente) y sin fallos de visibilidad: cada alta y actualización se lee con sus valores nuevos y cada baja desaparece.

**Duplicados.** La regla elegida es `score_lexico` en las 4 configuraciones, como en Qdrant, con los mismos resultados en desarrollo:

| Configuración | Umbral | F1 (desarrollo) | Igual que Qdrant |
|---|---|---|---|
| OpenAI · `titulo` | 0,8095 | 0,857 | Sí |
| OpenAI · `completo` | 0,7352 | 1,000 | Sí |
| local · `titulo` | 0,9431 | 1,000 | Sí |
| local · `completo` | 0,9111 | 1,000 | Sí |

Los umbrales coinciden con los de Qdrant hasta la sexta cifra decimal; las diferencias siguientes vienen de cómo calcula cada motor el score.

**Consultas filtradas.** Las 4 consultas con filtro de marca (Einhell, Apple, NIKE, SAMSUNG) devuelven 10 resultados, todos de la marca pedida, en las 4 configuraciones.

## Latencia

`scripts/experimentos/medir_latencia.py` mide los dos motores en la misma sesión: las 24 consultas (desarrollo, evaluación y filtradas), 20 repeticiones, alternando en cada repetición qué motor va primero, con los mismos vectores de consulta (ya calculados) y tras 5 búsquedas de calentamiento por motor. Son 480 mediciones por motor y configuración.

| Configuración | Qdrant p50 | Qdrant p95 | Chroma p50 | Chroma p95 |
|---|---|---|---|---|
| OpenAI · `titulo` | 34,0 ms | 55,6 ms | 246,6 ms | 384,3 ms |
| OpenAI · `completo` | 31,8 ms | 54,9 ms | 239,3 ms | 347,1 ms |
| local · `titulo` | 30,1 ms | 50,7 ms | 236,4 ms | 347,8 ms |
| local · `completo` | 31,7 ms | 51,2 ms | 241,1 ms | 389,1 ms |

![Latencia de la búsqueda por configuración y motor](../img/comparativa_latencia.png)

**Qué mide.** El tiempo de una llamada a `buscar_vector` desde Python: además de la búsqueda, en los dos motores incluye comprobar que la colección existe y tiene puntos. Los servidores corren en Docker en el mismo equipo y se consultan por HTTP. No incluye el cálculo del vector de la consulta.

**Resultado.** Chroma tarda unas 7 veces más que Qdrant en todas las configuraciones, con la misma calidad. La latencia apenas depende de la dimensión del vector (1.536 en OpenAI, 384 en local) en ninguno de los dos motores.

## Conclusión

Con los mismos vectores y los mismos parámetros de HNSW, los dos motores devuelven resultados de la misma calidad, aplican igual los filtros y los eventos, y llevan a los mismos umbrales de duplicados. La diferencia está en la latencia, unas 7 veces menor en Qdrant, y en el tamaño de la imagen del servidor (286 MB Qdrant v1.20.3, 826 MB Chroma 1.5.9). Qdrant sigue siendo el motor de la configuración final.
