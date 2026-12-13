# Experimentos

[Volver a Análisis y resultados](README.md)

Los scripts de [`scripts/experimentos/`](../../scripts/experimentos/) miden cosas que no forman parte del recorrido de la práctica: la aplicación funciona sin ejecutarlos. Cada uno responde a una pregunta y escribe su detalle en `resultados/experimentos/`.

Se ejecutan en el equipo, desde la raíz del repositorio y con las colecciones ya ingeridas ([Instalación](../instalacion/README.md#cómo-se-ejecutan-las-órdenes)). Conviene que no haya otra carga en el equipo: casi todos miden tiempos.

| Script | Pregunta | Escribe | Resultados en |
|---|---|---|---|
| `medir_latencia.py` | ¿Cuánto tarda la búsqueda densa en cada motor, medidos en la misma sesión? | `latencia_motores*.json` | [Por motor](por-motor.md) |
| `medir_tiempos.py` | ¿Cuánto tarda la ingesta, repetida varias veces? | `tiempos_ingesta*.json` | [Bitácora de la entrega 9](../desarrollo/entrega-09-mediciones-de-tiempo.md) |
| `medir_filtro_postgres.py` | ¿Devuelve PostgreSQL resultados completos con filtro de marca, según `iterative_scan`? | `filtro_postgres__<coleccion>.json` | [Por motor](por-motor.md#el-filtro-de-marca-en-postgresql) |
| `medir_filtro_opensearch.py` | ¿Lo mismo en OpenSearch, con el filtro dentro de la consulta k-NN? | `filtro_opensearch__<coleccion>.json` | [Por motor](por-motor.md#opensearch) |
| `medir_bm25.py` | ¿Cuánto se puede acelerar la híbrida con el BM25 en la aplicación, sin cambiar el ranking? | `bm25_variantes.json` | [Optimización del BM25](optimizacion-bm25.md) |
| `medir_escala.py` | ¿Cómo crecen los tiempos con 1.500, 15.000 y 150.000 productos? Mide una combinación en una colección temporal | `escala.json` | [Cómo crecen los tiempos](escala.md) |
| `lanzar_escala.py` | Lanza la medición de escala completa, con un solo motor en marcha cada vez | (lo de `medir_escala.py`) | [Cómo crecen los tiempos](escala.md) |

`equipo.py` no se ejecuta solo: anota el equipo en los resultados de escala.

## Cómo se ejecutan

```bash
python scripts/experimentos/medir_latencia.py --motores qdrant chroma
python scripts/experimentos/medir_tiempos.py --repeticiones 5
python scripts/experimentos/medir_filtro_postgres.py
python scripts/experimentos/medir_filtro_opensearch.py
python scripts/experimentos/medir_bm25.py --motores qdrant chroma --repeticiones 20
python scripts/experimentos/lanzar_escala.py                # horas; --sin-150000 para los tamaños pequeños
python scripts/experimentos/lanzar_escala.py --solo-mostrar # solo escribe las órdenes
```

- **Opciones.** Cada script las describe con `--help` y en su cabecera.
- **Coste.** Con la caché de embeddings llena, ninguno llama a la API. `medir_tiempos.py` borra y vuelve a crear las colecciones; los demás no las modifican (`medir_escala.py` crea las suyas, `aurum__escala__<tamaño>`, y las borra). `lanzar_escala.py` para y arranca los contenedores de los motores.
- **Ejecuciones parciales.** `medir_bm25.py` guarda cada pareja de motor y representación al terminarla y, al repetirlo con otras, conserva las ya medidas.

## `bm25_variantes.json`

`medidas` es una lista con una entrada por motor y representación:

| Clave | Contenido |
|---|---|
| `motor`, `representacion`, `coleccion`, `documentos`, `consultas`, `repeticiones` | Qué se midió |
| `arranque` | `leer_documentos`, `construir_indice` y `primera_consulta` (con un motor recién creado, sin índice): cada una con `p50_ms`, `min_ms`, `max_ms` y `mediciones`. Además, `memoria_indice_mb` |
| `disco` | `guardar`, `cargar` y `comprobar_recuento` (mismo formato) y `tamano_mb` del índice guardado |
| `incremental` | `construir_ms`, `baja_por_documento_ms`, `alta_por_documento_ms`, `documentos_tocados` y `consultas_distintas_tras_bajas` frente a un índice reconstruido |
| `filtros_precalculados` | `precalcular_ms` y número de filtros (`marcas`) |
| `fases_de_la_actual` | p50 y p95 de `densa`, `filtro`, `bm25` y `fusion` en la búsqueda sin optimizar |
| `latencia` | p50, p95 y número de mediciones de cada variante |
| `consultas_con_el_mismo_ranking` | En cuántas consultas cada variante devuelve el mismo top-10, en el mismo orden, que la búsqueda sin optimizar |
