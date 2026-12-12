# Investigación y desarrollo

Proceso general seguido para construir el sistema: qué se investigó, qué se decidió y por qué, y qué hace cada script y módulo del repositorio. El protocolo de pruebas común está en [Diseño experimental](../analisis/metodologia.md), y los resultados de cada proveedor de embeddings, en sus propios documentos ([OpenAI](entrega-01-pruebas-openai.md), [modelo local](entrega-01-pruebas-modelo-local.md)).

## 1. Exploración de los datos

Script: [`scripts/explorar_datos.py`](../../scripts/explorar_datos.py). Lee todos los ficheros de `datos/` y muestra recuentos, valores ausentes, longitudes y comprobaciones cruzadas.

```bash
python scripts/explorar_datos.py
```

Hallazgos sobre el catálogo completo (15.000 productos):

| Aspecto | Resultado | Consecuencia para el diseño |
|---|---|---|
| IDs | 15.000 `record_id` y 15.000 `product_id` únicos | `record_id` (UUIDv5 estable) se usa como ID del punto en Qdrant: base de la ingesta idempotente |
| Marca vacía | 658 productos | Se guarda como `null` en la payload; esos productos nunca aparecen en una búsqueda filtrada por marca |
| Color vacío | 5.609 productos | Igual: `null`, no la cadena `"nan"` |
| `locale`, `catalog_version`, `active` | Todos `es`, `1` y `True` | Se guardan tipados (`int`, `bool`) para poder filtrar por ellos |
| HTML en `text` | 5.588 textos con etiquetas (`<p>`, `<br>`…) | Se limpia antes de codificar: el HTML es ruido para el modelo |
| Longitud de `text` | Mediana 935 caracteres, p90 2.919, máximo 3.000 (truncado en origen) | Cabe en el límite de OpenAI; el modelo local (512 tokens) cortará los más largos |
| Marcas distintas | 9.055, escritas de formas distintas | El filtro de marca es exacto sobre el valor guardado; no se normalizan marcas a mano (el README de los datos pide no corregir el dataset) |

Otros ficheros:

| Fichero | Resultado |
|---|---|
| `relevancias_desarrollo.csv` | 248 juicios (E 121, S 77, I 46, C 4); todos los productos juzgados están en el catálogo. Entre 16 y 40 juicios por consulta |
| `consultas_filtradas.csv` | Las cuatro marcas (Einhell 30, Apple 100, NIKE 295, SAMSUNG 155 productos) existen con esa grafía exacta |
| `eventos_catalogo.csv` | 24 eventos: 8 actualizaciones (UPSERT de productos existentes, versión 2), 8 eliminaciones (DELETE) y 8 altas (UPSERT de productos `AURUM-NEW-*`) |
| `altas_desarrollo.csv` | 14 casos: 7 duplicados y 7 no duplicados |

## 2. Decisiones de diseño

| Tema | Decisión | Motivo |
|---|---|---|
| Motor | Qdrant v1.20.3 en Docker, con su SDK nativo (`qdrant-client`) | Expone el estado de indexación y el recuento, permite configurar el HNSW y filtrar por payload dentro de la consulta |
| Métrica | Coseno | Los vectores se normalizan a norma 1; con coseno, el score es una similitud en [-1, 1] donde más alto es más parecido |
| Índice | HNSW con `m=16`, `ef_construct=128`, `hnsw_ef=128` en búsqueda | Valores estándar para un catálogo de este tamaño; la fidelidad se mide contra búsqueda exacta |
| Umbral de indexación | `indexing_threshold` de 100 KB | El umbral se aplica **a cada segmento**. Primera prueba con 1.000 KB: la muestra con e5 (384 dimensiones, 4 segmentos de unos 576 KB) quedó en estado `green` pero con 0 vectores indexados, y la espera de indexación lo detectó y rechazó la colección. Con 100 KB se construye el HNSW en la muestra y en el catálogo |
| Representaciones textuales | `titulo` (título y marca) y `completo` (campo `text` sin HTML) | Son las dos configuraciones comparadas con cada proveedor de embeddings |
| Caché de embeddings | SQLite en `cache/embeddings/` | Ver README, «Caché de embeddings y control de costes» |
| Valores ausentes | Celda vacía → `None` → `null` en Qdrant | Política única en todo el sistema |
| Identificador de los puntos | `record_id` (UUIDv5 del manifiesto) como ID del punto en Qdrant | Repetir la ingesta o un evento sobrescribe el mismo punto: ingesta idempotente |
| Filtros | Marca y `active` como condiciones de payload dentro de la consulta, con índice de payload | El filtro se aplica durante la búsqueda, no después: siempre devuelve 10 resultados de la marca si existen |
| Duplicados | Top-5 candidatos de Qdrant; regla `score_lexico` (umbral calibrado en desarrollo + desempate por título) | Justificación en [Pruebas con OpenAI](entrega-01-pruebas-openai.md), prueba 5 |
| Orden de ejecución | Métricas sobre el catálogo original; eventos, duplicados y resultados sobre el catálogo final | Ver [Diseño experimental](../analisis/metodologia.md#5-orden-de-ejecución) |

## 3. Módulos y scripts

| Módulo | Responsabilidad |
|---|---|
| [`config.toml`](../../config.toml) | Configuración de la ejecución: proveedor y modelos, representaciones, parámetros de Qdrant y del HNSW, regla de duplicados |
| [`aurum/config.py`](../../aurum/config.py) | Carga `config.toml` y `.env`; nombres de colección |
| [`aurum/datos.py`](../../aurum/datos.py) | Lectura de los CSV, política de nulos, limpieza del texto, representaciones y payload |
| [`aurum/embeddings.py`](../../aurum/embeddings.py) | Proveedores OpenAI y local con una interfaz común y caché persistente; errores de proveedor no disponible |
| [`aurum/almacen.py`](../../aurum/almacen.py) | Conexión con Qdrant, creación de colecciones (HNSW, índices de payload), ingesta por lotes con *upsert*, espera de indexación y limpieza (solo colecciones `aurum__*` y solo con confirmación) |
| [`aurum/busqueda.py`](../../aurum/busqueda.py) | Búsqueda por vector o por texto, con filtro de marca y de productos activos; búsqueda exacta para medir la fidelidad del ANN |
| [`aurum/lexico.py`](../../aurum/lexico.py) | Baseline BM25 propio (tokenizador sin acentos, `k1=1,5`, `b=0,75`) |
| [`aurum/hibrido.py`](../../aurum/hibrido.py) | Fusión RRF de rankings para la búsqueda híbrida BM25 + vectores (entrega 6, [Búsqueda híbrida](entrega-06-busqueda-hibrida.md)) |
| [`aurum/metricas.py`](../../aurum/metricas.py) | nDCG@10, Recall@10, MRR@10, fracción del top-10 con juicio y percentiles de latencia |
| [`aurum/ordenes.py`](../../aurum/ordenes.py) | Las órdenes de la línea de comandos: `ingestar`, `evaluar`, `buscar`, `eventos`, `duplicados`, `resultados`, `limpiar` y, desde la entrega 6, `hibrido`; escriben `resultados/` |
| [`aurum/__main__.py`](../../aurum/__main__.py) | Punto de entrada `python -m aurum` y traducción de los errores previstos a mensajes y código de salida 2 |
| [`scripts/explorar_datos.py`](../../scripts/explorar_datos.py) | Exploración inicial de los datos (sección 1) |
| [`scripts/analizar_errores.py`](../../scripts/analizar_errores.py) | nDCG por consulta y top-10 con etiquetas ESCI, para atribuir errores (prueba 6 de [Pruebas con OpenAI](entrega-01-pruebas-openai.md)) |
| [`tests/`](../../tests/) | 20 pruebas automáticas (`pytest`): datos, embeddings y métricas, y Qdrant (idempotencia, lotes, filtros, mutaciones, formato, colección vacía y limpieza). Las de Qdrant usan una colección temporal propia. Desde la entrega 4, si Qdrant no está levantado terminan en error en vez de saltarse, y se ejecutan en GitHub Actions en cada push ([Integración continua](entrega-04-integracion-continua.md)); la entrega 5 añade las de Chroma y la regla del motor seleccionado, y la entrega 6 las de la fusión RRF (`tests/test_hibrido.py`) |
| [`scripts/grafica_hibrida.py`](../../scripts/grafica_hibrida.py) | Gráfica de nDCG@10 de BM25, denso e híbrido por configuración (entrega 6) |

## 4. Incidencias del entorno

Problemas del entorno de trabajo (no del sistema de búsqueda) encontrados durante el desarrollo.

### Los scripts `uv-*.ps1` se cortaban al redirigir su salida de errores (2026-12-10, 12:32–12:37) — solucionado

**Qué pasó.** Al añadir `pytest` como dependencia de desarrollo, se lanzó `.\uv-add.ps1 --dev pytest` en segundo plano con toda su salida redirigida a un fichero (`*>`). Terminó con código 1 sin instalar nada; el registro solo contenía las dos líneas que escribe el propio script, ninguna de `uv`. Lanzado de nuevo sin redirección, instaló `pytest` sin problemas.

**Causa, confirmada por reproducción.** Repitiendo la misma orden con `*>` en primer plano apareció el error:

```
uv.exe : Resolved 90 packages in 7ms
+ & uv add @AddArgs
    + FullyQualifiedErrorId : NativeCommandError
```

1. `uv` escribe su progreso normal (`Resolved…`, `Prepared…`, `Installed…`) por la salida de errores, aunque no haya ningún error.
2. En PowerShell 5.1, al redirigir la salida de errores de un programa externo, cada línea se convierte en un registro de error (`NativeCommandError`).
3. Los scripts fijan `$ErrorActionPreference = "Stop"`: la primera línea de progreso los detiene antes de que `uv` termine.

**Alcance.** Afecta a los seis scripts `uv-*.ps1`, que comparten esa estructura, y solo cuando se redirige su salida de errores. No afecta al sistema ni a los resultados: en este caso no llegó a instalarse nada y el entorno quedó intacto.

**Cómo se procedió.** Mientras tanto, los scripts se lanzaron sin redirigir su salida de errores. La corrección de fondo se registró como incidencia del entorno de trabajo y se resolvió aparte, porque los scripts proceden de una plantilla compartida con otros proyectos.

**Solución (2026-12-10, 18:22).** Se corrigió la plantilla común y se copiaron al proyecto las seis versiones nuevas. El cambio está en la llamada a `uv`:

```powershell
$ErrorActionPreference = "Continue"
& uv sync @SyncArgs
$exitCode = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($exitCode -ne 0) {
    exit $exitCode
}
```

- El script sigue deteniéndose ante cualquier error propio (`"Stop"`), salvo durante la llamada a `uv`. Ahí, una línea de progreso convertida en error ya no lo corta.
- El resultado se decide por el código de salida de `uv` (`$LASTEXITCODE`), que el script devuelve tal cual, y no por lo que `uv` escriba en la salida de errores.

**Comprobación en el proyecto**, con toda la salida redirigida (`*>`):

| Orden | Código esperado | Código obtenido |
|---|---|---|
| `.\uv-sync.ps1` | 0, `uv` termina («Checked 69 packages») | 0 |
| `.\uv-run.ps1 python -c "import sys; sys.exit(3)"` | 3, el del programa | 3 |
| `.\uv-add.ps1` con un paquete que no existe | distinto de 0 | 1 |

En el fichero de registro, PowerShell 5.1 sigue mostrando la primera línea de progreso de `uv` («Resolved 90 packages…») con el formato de error (`NativeCommandError`); las siguientes salen como texto normal. Es solo presentación: la orden termina y el código de salida es el correcto.

### Ejecución desatendida: código de salida vacío y salida de Python retenida (2026-12-10, 13:31–15:22)

**Contexto.** Durante la tarde, las órdenes de `python -m aurum` y los scripts de análisis se ejecutaron sin supervisión mediante scripts auxiliares de PowerShell 5.1 (no versionados: son herramientas de trabajo, no parte del sistema). Uno de ellos lanzaba cada tarea con `Start-Process -PassThru`, esperaba con `WaitForExit()` y registraba `ExitCode`, con la salida redirigida a ficheros.

**Problema 1: el código de salida salía vacío** (`rc=` sin valor), incluso en tareas terminadas correctamente.

- **Causa.** Comportamiento conocido de PowerShell 5.1 (.NET Framework): el objeto que devuelve `Start-Process -PassThru` no conserva el código de salida si no se ha consultado su `Handle` antes de que el proceso termine.
- **Cómo se procedió.** Cada tarea escribe su propio código de salida al final de su salida (`"rc=$LASTEXITCODE"`), de modo que el resultado se puede comprobar igualmente. La corrección de fondo (leer `$p.Handle` justo después de `Start-Process`) se ha enviado a la gestión del entorno de trabajo, porque afecta a cualquier script que use ese patrón.

**Problema 2: no se veía el progreso de Python mientras se ejecutaba.** El fichero de salida de un análisis de casi dos minutos (15:19:08–15:20:48) permaneció vacío hasta el final, y todo apareció de golpe.

- **Causa.** No es un fallo: cuando la salida de Python va a un fichero en lugar de a una consola, Python la acumula en memoria y la escribe en bloques o al terminar. Se omitió desactivarlo.
- **Cómo se procedió.** Las tareas siguientes fijan `PYTHONUNBUFFERED=1` (equivalente a `python -u`), que hace que cada línea se escriba en cuanto se imprime.

**Problema 3: un script de análisis falló al leer los resultados.** Supuso que `por_consulta`, en `resultados/experimentos/evaluacion__*.json`, era una lista; es un diccionario indexado por `query_id`. Terminó con código 1 sin producir nada.

- **Causa.** Error del script, que no comprobó la estructura antes de usarla, y un hueco de documentación: el formato de esos JSON no estaba descrito.
- **Cómo se procedió.** Se corrigió el script y se añadió al README la sección «Formato de los JSON de `resultados/experimentos/`», con las claves de cada fichero y un ejemplo de lectura, para que quien los analice (también el corrector) no tropiece con lo mismo.

*(Este documento se amplía a medida que se añaden módulos y scripts.)*
