# Aurum Market: búsqueda semántica y control de catálogo

[![Pruebas](https://github.com/serpegon11710-byte/pontia-bbdd-vectorial/actions/workflows/pruebas.yml/badge.svg)](https://github.com/serpegon11710-byte/pontia-bbdd-vectorial/actions/workflows/pruebas.yml)

Práctica de evaluación de la asignatura Bases de Datos Vectoriales (Pontia). Sistema de búsqueda semántica de productos y detección de altas duplicadas sobre una base de datos vectorial (Qdrant, comparada con Chroma), sin modelos generativos.

## Entregas

Cada entrega es un commit con una etiqueta de Git del mismo título, para ir directamente a esa versión:

```bash
git checkout entrega-1-openai-local   # o cualquier otra etiqueta de la tabla
git tag -n                            # lista las etiquetas con su título
```

| Entrega | Título del commit | Etiqueta | Contenido |
|---|---|---|---|
| 1 | Entrega 1: ejercicio completo con OpenAI y modelo local | `entrega-1-openai-local` | Qdrant en Docker con dos proveedores de embeddings (OpenAI `text-embedding-3-small` y `intfloat/multilingual-e5-small` en local) y dos representaciones textuales cada uno, frente a un baseline BM25; ingesta idempotente, búsqueda con filtro de marca, eventos, duplicados, métricas, atribución de errores, comparación entre modelos, resultados e informe |
| 2 | Entrega 2: aplicación en Docker con torch y selección de proveedor | `entrega-2-docker` | Aplicación en contenedor (imagen `aurum:cpu`, con `torch` para CPU) y variable `AURUM_PROVEEDOR` para elegir el proveedor de embeddings |
| 3 | Entrega 3: imagen de la aplicación publicada en ghcr.io | `entrega-3-ghcr` | Imagen ya construida y pública en `ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial`, descargable sin construirla |
| 4 | Entrega 4: pruebas automáticas en GitHub Actions | `entrega-4-ci` | Las pruebas de `tests/` se ejecutan en GitHub Actions en cada push, con Qdrant como contenedor de servicio |
| 5 | Entrega 5: Chroma como segundo motor y comparación de 8 configuraciones | `entrega-5-chroma` | Chroma en Docker como segundo motor vectorial, con el mismo protocolo que Qdrant; opción `--motor` y variable `AURUM_MOTOR`; comparación de 2 motores × 2 proveedores × 2 representaciones con gráficas; CI con los dos motores |
| 6 | Entrega 6: búsqueda híbrida BM25 + vectores | `entrega-6-hibrida` | Fusión RRF del ranking denso y del BM25 (orden `hibrido`), comparada con cada uno por separado en las 8 configuraciones; mejora a los dos en las 4 combinaciones de proveedor y representación |

Las entregas siguientes a la primera son ampliaciones posteriores sobre el mismo repositorio.

## Informe y resultados principales

El informe de la práctica está en [informe/informe.pdf](informe/informe.pdf). Su fuente, legible directamente en GitHub, es [informe/informe.md](informe/informe.md). Narra el problema, las alternativas probadas, la arquitectura, los resultados y la decisión recomendada; el detalle de cada prueba está en los documentos de `docs/`.

Calidad de la búsqueda sobre las 8 consultas de desarrollo (relevancia ESCI; para Recall y MRR cuentan como relevantes Exact y Substitute):

| Sistema | nDCG@10 | Recall@10 | MRR@10 |
|---|---|---|---|
| BM25 · `titulo` | 0,530 | 0,196 | 0,828 |
| BM25 · `completo` | 0,552 | 0,187 | 0,750 |
| local · `titulo` | 0,540 | 0,199 | 0,646 |
| local · `completo` | 0,526 | 0,207 | 0,719 |
| OpenAI · `titulo` | 0,580 | 0,199 | 0,875 |
| **OpenAI · `completo`** | **0,625** | **0,232** | **0,875** |

- **Configuración final** (la de `config.toml`, que genera los ficheros oficiales de `resultados/`): OpenAI `text-embedding-3-small` con la representación `completo`, Qdrant con HNSW coseno y la regla de duplicados `score_lexico` con umbral 0,7352 (F1 = 1,000 en desarrollo).
- **Alternativa sin coste ni clave:** el modelo local con la representación `titulo`.
- **Búsqueda híbrida** (entrega 6): fusionar el ranking denso con el BM25 (RRF) mejora a los dos en las 4 combinaciones. Llega a nDCG 0,662 con OpenAI `completo` y a 0,644 con el modelo local `titulo`. Se evalúa aparte y no cambia la configuración final, porque el BM25 vive en Python y no aplica los filtros ni los eventos ([Búsqueda híbrida](docs/09-busqueda-hibrida.md)).
- El top-10 del índice HNSW coincide al 100 % con la búsqueda exacta en todas las configuraciones: las diferencias vienen del modelo y de la representación, no del índice.

Para regenerar el PDF a partir del Markdown (necesita Microsoft Edge o Google Chrome, y conexión para dibujar el diagrama):

```bash
uv run --with markdown python scripts/generar_informe.py
```

En Windows: `.\uv-run.ps1 --with markdown python scripts/generar_informe.py` (ver «Entorno de Python en Windows»). El paquete `markdown` solo se carga para esa ejecución; no es una dependencia del proyecto.

## Documentación

| Documento | Contenido |
|---|---|
| [Informe](informe/informe.pdf) | Informe de la práctica (fuente en [Markdown](informe/informe.md)) |
| [Arquitectura](docs/arquitectura.md) | Diagrama del sistema y flujo de ingesta, búsqueda, mutaciones y duplicados |
| [Investigación y desarrollo](docs/01-investigacion-y-desarrollo.md) | Exploración de los datos, decisiones de diseño y qué hace cada script y módulo |
| [Diseño experimental](docs/02-diseno-experimental.md) | Protocolo común que se repite con cada modelo: configuraciones comparadas, pruebas y métricas |
| [Pruebas con OpenAI](docs/03-pruebas-openai.md) | Resultados del protocolo con `text-embedding-3-small` |
| [Pruebas con el modelo local](docs/04-pruebas-modelo-local.md) | Instalación del modelo `multilingual-e5-small`, resultados del protocolo y comparación con OpenAI |
| [Integrar torch en Docker](docs/05-torch-en-docker.md) | Aplicación en contenedor con `torch` y selección de proveedor (entrega 2) |
| [Generación de la imagen](docs/06-generacion-imagen.md) | Construcción y publicación de la imagen en `ghcr.io` (entrega 3) |
| [Integración continua](docs/07-integracion-continua.md) | Pruebas automáticas en GitHub Actions (entrega 4; con los dos motores desde la entrega 5) |
| [Chroma como segundo motor](docs/08-chroma.md) | Adaptador de Chroma, protocolo repetido en los dos motores y comparación de las 8 configuraciones (entrega 5) |
| [Búsqueda híbrida](docs/09-busqueda-hibrida.md) | Fusión RRF de BM25 y vectores, resultados frente a cada sistema por separado y hallazgo sobre el estado de la colección al evaluar (entrega 6) |

## Requisitos

- Docker, para ejecutar Qdrant y Chroma (y la aplicación, en los modos 2 y 3).
- Para ejecutar la aplicación en el equipo (modo 1): Python 3.13 y [uv](https://docs.astral.sh/uv/).

## Modos de ejecución

El sistema tiene dos piezas: la **base de datos vectorial** (Qdrant, y Chroma para la comparación), que siempre se ejecuta en Docker, y la **aplicación de Python** (ingesta, búsqueda y evaluación), que puede ejecutarse en el equipo o en un contenedor:

| Modo | Qdrant | Aplicación de Python | Qué necesita |
|---|---|---|---|
| 1. Trabajar en local | Docker | En el equipo, con uv | Python 3.13, uv y Docker |
| 2. Construir la imagen | Docker | Contenedor construido a partir del `Dockerfile` del repositorio | Docker |
| 3. Descargar la imagen | Docker | Contenedor con la imagen publicada en `ghcr.io` | Docker |

En los tres modos, la aplicación puede calcular los embeddings con dos proveedores: **OpenAI** (`text-embedding-3-small`, requiere `OPENAI_API_KEY`) o **local** (`intfloat/multilingual-e5-small`, con `torch` en CPU y sin claves). El proveedor por defecto es el de `config.toml` (`openai`); se cambia sin editarlo con la variable `AURUM_PROVEEDOR=local` (en `.env` o con `-e` en Docker), y la opción `--proveedor` de cada orden prevalece sobre ambos.

La base de datos se elige igual: por defecto, la de `config.toml` (`qdrant`, la de la configuración final); `AURUM_MOTOR=chroma` la cambia, y la opción `--motor qdrant|chroma` de cada orden prevalece sobre ambos. Los resultados de Chroma se guardan aparte (prefijo `chroma__`) y nunca sustituyen a los oficiales.

### 1. Trabajar en local

Los motores corren en Docker y el código, en el entorno virtual del equipo. Recorrido completo, desde la raíz del repositorio, con la configuración de `config.toml` (por defecto: OpenAI y representación `completo`):

```bash
# 1. Entorno y datos
.\uv-sync.ps1                       # Windows (en Linux/macOS: uv sync)
cp .env_template .env               # y rellenar OPENAI_API_KEY
# copiar la carpeta de datos de la actividad en datos/ (sección «Datos»)

# 2. Levantar los motores
docker compose up -d                # Qdrant v1.20.3 en http://localhost:6333 y Chroma 1.5.9 en http://localhost:8000

# 3. Ingerir (embeddings con caché + upsert idempotente + espera de indexación)
python -m aurum ingestar --representaciones titulo completo

# 4. Evaluar: métricas de desarrollo, baseline BM25, fidelidad ANN y latencia
python -m aurum evaluar --representaciones titulo completo
python -m aurum hibrido --representaciones titulo completo   # entrega 6: BM25, denso e híbrido (RRF); antes de los eventos (docs/09)

# 5. Eventos, duplicados y resultados (por cada representación)
python -m aurum eventos     --representacion completo
python -m aurum duplicados  --representacion completo
python -m aurum resultados  --representacion completo

# 6. Pruebas (también se ejecutan en GitHub Actions en cada push; ver docs/07)
python -m pytest tests              # el motor seleccionado tiene que estar levantado; si no, sus pruebas fallan

# 7. Limpiar (borra solo las colecciones aurum__*; sin --confirmar no borra nada)
python -m aurum limpiar --confirmar
docker compose down                 # añadir -v para borrar también el volumen de datos
```

`python` es el del entorno virtual (`.\.venv\Scripts\python.exe` en Windows, o con el entorno activado). Todas las órdenes aceptan `--motor qdrant|chroma`, `--proveedor openai|local` y `--muestra` (catálogo de 1.500 productos, para pruebas rápidas). Ayuda: `python -m aurum --help`.

| Paso | Tiempo aproximado en el equipo de desarrollo (i7-6700HQ, 16 GB) |
|---|---|
| `ingestar`, OpenAI, dos representaciones | ~8 min la primera vez; segundos después (caché) |
| `ingestar`, modelo local, dos representaciones | ~15 min `titulo` + ~80 min `completo` la primera vez (CPU) |
| `evaluar` | ~1 min |
| `eventos`, `duplicados`, `resultados` | segundos cada una |

### Dónde quedan los resultados

```
resultados/
├── resultados_busqueda.csv        ← entregables oficiales: configuración elegida en config.toml
├── resultados_duplicados.csv
├── metricas_desarrollo.json          (incluye la comparativa de todas las configuraciones)
├── consultas_filtradas.json
├── <proveedor>__<representacion>/ ← los mismos ficheros para cada configuración probada en Qdrant,
│                                     más resultados_duplicados__<regla>.csv por variante de regla
├── chroma__<proveedor>__<repr>/   ← lo mismo para cada configuración probada en Chroma
└── experimentos/                  ← detalle: métricas por consulta, IDs recuperados, eventos, duplicados,
                                      latencia_motores.json y comparativa_8_configuraciones.json
```

### Formato de los JSON de `resultados/experimentos/`

Para analizar los resultados con un script propio, conviene conocer su estructura. Un caso real: durante el desarrollo, un script de análisis supuso que `por_consulta` era una lista y falló, porque es un **diccionario indexado por `query_id`** (ver [Investigación y desarrollo](docs/01-investigacion-y-desarrollo.md#4-incidencias-del-entorno)).

| Fichero | Claves principales |
|---|---|
| `ingesta__<coleccion>.json` | `coleccion`, `proveedor`, `modelo`, `dimension`, `representacion`, `productos`, `textos_calculados_en_esta_ejecucion`, `llamadas_api`, `segundos_embeddings`, `segundos_ingesta`, `estado_final` (estado, puntos, vectores indexados, segmentos), `entorno` |
| `evaluacion__<coleccion>.json` | `media` (`ndcg_at_10`, `recall_at_10`, `mrr_at_10`, `juzgados_en_top10`); `por_consulta`: **diccionario** `{query_id: {consulta, ndcg_at_10, recall_at_10, mrr_at_10, juzgados_en_top10, recuperados}}`, con `recuperados` = lista ordenada de `product_id`; `fidelidad_ann`; `latencia`; `configuracion`; `entorno` |
| `evaluacion__bm25__<representacion>.json` | `media`, `por_consulta` (mismo formato) y `configuracion` |
| `hibrido__<coleccion>.json` | `configuracion` (con `k_rrf` y `candidatos_por_ranking`); `media`: `{bm25, denso, hibrido}`, cada uno con las métricas medias; `barrido_k_rrf` (lista); `frente_al_denso` (consultas que mejoran, empeoran o quedan iguales); `por_consulta`: **diccionario** `{query_id: {consulta, ndcg_bm25, ndcg_denso, ndcg_hibrido, solape_denso_bm25_top10}}`; `latencia_ms`; `entorno` |
| `comparativa_hibrida__<proveedor>.json` | **Lista**: `{motor, proveedor, representacion, sistema, ndcg_at_10, recall_at_10, mrr_at_10, juzgados_en_top10}`, con `sistema` = `bm25`, `denso` o `hibrido` |
| `comparativa__<proveedor>.json` | **Lista** de sistemas: `{sistema, ndcg_at_10, recall_at_10, mrr_at_10, juzgados_en_top10}`, más `fidelidad_ann`, `p50_ms` y `p95_ms` en los densos |
| `eventos__<coleccion>.json` | Recuentos (`recuento_inicial`, tras cada ejecución y esperado), `idempotente`, `operaciones` por tipo, `verificacion` (lista: `sequence`, `tipo`, `product_id`, `visible_por_id_ms`, `visible_por_busqueda_ms`) y `fallos_de_visibilidad` |
| `duplicados__<coleccion>.json` | `regla_elegida`, `delta_lexico`, `reglas_calibradas_en_desarrollo` (por regla: `umbral`, TP/FP/FN/TN, `precision`, `recall`, `f1`, `errores`, `barrido`), `casos_desarrollo` y `casos_evaluacion` (listas: `incoming_id`, `titulo_alta`, `top`, `score`, `margen`, `es_duplicado`, `referencia`) |

`<coleccion>` es `aurum__<proveedor>__<representacion>` en Qdrant y `chroma__aurum__<proveedor>__<representacion>` en Chroma (los ficheros de comparativa de Chroma son `comparativa__chroma__<proveedor>.json`). Los JSON de la entrega 5 incluyen además el campo `motor`. `metricas_desarrollo.json`, en la raíz de `resultados/` y en cada carpeta de configuración, reúne las métricas medias, la latencia, la fidelidad ANN, el baseline BM25 y la `comparativa` de todas las configuraciones evaluadas.

Ejemplo de lectura en Python:

```python
import json
ev = json.load(open("resultados/experimentos/evaluacion__aurum__openai__completo.json", encoding="utf-8"))
for query_id, c in ev["por_consulta"].items():
    print(query_id, c["consulta"], round(c["ndcg_at_10"], 3), c["recuperados"][:3])
```

### Fallos previsibles

| Síntoma | Causa y solución |
|---|---|
| `Qdrant no responde en http://localhost:6333` o `Chroma no responde en http://localhost:8000` | El contenedor no está levantado: `docker compose up -d` (y Docker Desktop arrancado) |
| `Falta OPENAI_API_KEY` u `OpenAI rechaza la clave` | Clave ausente, caducada o sin saldo en `.env`; o usar `--proveedor local` |
| `No se encuentra ...\datos\...` | Falta la carpeta `datos/` (sección «Datos») |
| `La colección ... no existe o está vacía` | Ejecutar antes `ingestar` con el mismo motor, proveedor y representación |
| `La colección no quedó lista a tiempo` | Qdrant no terminó de indexar en `espera_indexacion_s`; repetir o ampliar el tiempo en `config.toml` |
| `... tiene dimensión X y el modelo produce Y` | La colección se creó con otro modelo: `ingestar --recrear` |

### 2. Construir la imagen

Para ejecutarlo todo en contenedores, sin instalar Python. La imagen de la aplicación (`aurum:cpu`) incluye el código, sus dependencias y `torch` para CPU, y se construye en el propio equipo a partir del `Dockerfile` del repositorio. Detalle de las decisiones y pruebas en [Integrar torch en Docker](docs/05-torch-en-docker.md).

```bash
# 1. Configuración y datos (igual que en el modo 1)
cp .env_template .env               # OPENAI_API_KEY; opcional: AURUM_PROVEEDOR=local
# copiar la carpeta de datos de la actividad en datos/ (sección «Datos»)

# 2. Los motores y la imagen de la aplicación
docker compose up -d                # Qdrant y Chroma: la aplicación tiene el perfil «app»
docker compose build app            # imagen aurum:cpu (~8 min la primera vez, 2,2 GB)

# 3. Las mismas órdenes del modo 1, cada una en un contenedor temporal
docker compose run --rm app ingestar --representaciones titulo completo
docker compose run --rm app evaluar --representaciones titulo completo
docker compose run --rm app eventos
docker compose run --rm app duplicados
docker compose run --rm app resultados

# Con el modelo local, sin clave de OpenAI
docker compose run --rm -e AURUM_PROVEEDOR=local app ingestar --representaciones titulo

# En Chroma en lugar de Qdrant
docker compose run --rm app ingestar --motor chroma --representaciones titulo completo
```

- El contenedor monta `datos/` (solo lectura), `cache/` y `resultados/` del repositorio: los resultados quedan en el mismo sitio que en el modo 1, y la caché de embeddings es compartida (lo pagado o calculado en un modo no se repite en el otro).
- El modelo local se descarga la primera vez (~470 MB) en el volumen `aurum_huggingface` y se conserva entre ejecuciones.
- Dentro de la red de Docker, la aplicación llega a Qdrant como `http://qdrant:6333` y a Chroma como `http://chroma:8000` (variables `QDRANT_URL` y `CHROMA_URL`, fijadas en `docker-compose.yml`).
- En la imagen no entra nada fuera de la lista blanca de `.dockerignore`: ni `.env`, ni datos, ni caché.
- Sin argumentos, el contenedor muestra la ayuda: `docker compose run --rm app`.

### 3. Descargar la imagen

Como el modo 2, pero sin construir nada: la imagen ya construida (2,2 GB) se descarga del registro de contenedores de GitHub, donde es pública. Detalle en [Generación de la imagen](docs/06-generacion-imagen.md).

```bash
# 1. Configuración y datos (igual que en el modo 1)
cp .env_template .env               # OPENAI_API_KEY; opcional: AURUM_PROVEEDOR=local
# copiar la carpeta de datos de la actividad en datos/ (sección «Datos»)

# 2. Descargar la imagen y darle el nombre que usa docker-compose.yml
docker pull ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu
docker tag ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu aurum:cpu

# 3. Qdrant y las mismas órdenes del modo 2 (no construye nada: la imagen ya existe)
docker compose up -d
docker compose run --rm app ingestar --representaciones titulo completo
docker compose run --rm app evaluar --representaciones titulo completo
```

El resto de órdenes y opciones son las del modo 2.

La imagen de esta entrega se construyó con su código y lo indica con la anotación OCI `org.opencontainers.image.version=entrega-6-hibrida`, el nombre de la etiqueta de Git de esa entrega. Incluye el cliente de Chroma y la orden `hibrido`, así que funciona con los dos motores (`--motor qdrant|chroma`).

### Imagen de esta entrega

`cpu` y `latest` son siempre la imagen de la última entrega. La de esta se descarga por su etiqueta:

```bash
docker pull ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:entrega-6-hibrida
docker tag ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:entrega-6-hibrida aurum:cpu
```

## Datos

La carpeta `datos/` **no se versiona**: contiene el material que entrega el docente para la actividad (catálogo, consultas, eventos y altas), y el repositorio es público. Además, así el corrector puede ejecutar el sistema con sus propios ficheros.

Antes de ejecutar nada, copia la carpeta de datos de la actividad en la raíz del repositorio, con esta ruta relativa:

```
datos/
├── catalogo_productos.csv.gz
├── catalogo_muestra.csv
├── consultas_desarrollo.csv
├── relevancias_desarrollo.csv
├── consultas_evaluacion.csv
├── consultas_filtradas.csv
├── eventos_catalogo.csv
├── altas_desarrollo.csv
├── altas_evaluacion.csv
└── manifest.json
```

`manifest.json` contiene los checksums SHA-256 de cada fichero, que permiten comprobar que los datos son los esperados.

## Entorno de Python en Windows: scripts `uv-*.ps1`

Las órdenes de referencia del proyecto son las de `uv` (`uv add`, `uv sync`…). En Windows, las que instalan paquetes en el `.venv` se ejecutan a través de un script de la raíz del repositorio, **lanzado desde la propia raíz**:

| Orden de referencia | En Windows |
|---|---|
| `uv add paquete` | `.\uv-add.ps1 paquete` |
| `uv sync [opciones]` | `.\uv-sync.ps1 [opciones]` |
| `uv remove paquete` | `.\uv-remove.ps1 paquete` |
| `uv run …` | `.\uv-run.ps1 …` |
| `uv pip install …` | `.\uv-pip-install.ps1 …` |
| `uv pip sync requirements.txt` | `.\uv-pip-sync.ps1 requirements.txt` |

**Por qué.** Por defecto, `uv` guarda su caché en el perfil del usuario (`%LOCALAPPDATA%\uv\cache`, en la unidad `C:`). Si el repositorio está en otra unidad, la caché y el `.venv` quedan en unidades distintas: `uv` no puede crear *hardlinks* y copia cada paquete. Con librerías grandes como `torch`, eso supone más tiempo y espacio en cada instalación. Los scripts fijan `UV_CACHE_DIR` en `<unidad actual>\.uv-cache` antes de llamar a `uv`, de modo que caché y entorno comparten unidad.

En Linux o macOS, o si el repositorio está en la misma unidad que el perfil, pueden usarse directamente las órdenes de `uv`.

**Salida redirigida.** Los scripts pueden lanzarse redirigiendo su salida de errores (`*>`, `2>` o `2>&1`) y devuelven el código de salida de `uv`. En PowerShell 5.1, la primera línea de progreso de `uv` («Resolved N packages…») aparece en el registro con formato de error (`NativeCommandError`), pero es solo presentación: la orden termina con normalidad. Una versión anterior de los scripts se cortaba en ese caso; el problema y su solución están en [Investigación y desarrollo](docs/01-investigacion-y-desarrollo.md#4-incidencias-del-entorno).

## Instalación

Todo lo que se instala sale de ficheros versionados: no hay que instalar nada a mano aparte de los requisitos.

### 1. Dependencias de Python

Están declaradas en `pyproject.toml` y fijadas en `uv.lock`. Se instalan con:

```powershell
.\uv-sync.ps1        # Windows (ver sección anterior)
```

```bash
uv sync              # Linux / macOS
```

| Paquete | Para qué se usa |
|---|---|
| `sentence-transformers` | Calcular los embeddings locales. Instala también `transformers` |
| `torch` | Motor de cálculo del modelo local. Se declara directamente para fijar su origen en Linux (la imagen de Docker): el índice de PyTorch para CPU, sin las bibliotecas de CUDA. En Windows y macOS se instala la de PyPI, que ya es para CPU |
| `openai` | Calcular los embeddings con la API de OpenAI |
| `qdrant-client` | SDK nativo de Qdrant: colecciones, ingesta, búsqueda y filtros |
| `chromadb-client` | Cliente HTTP ligero de Chroma (versión 1.5.9, la misma que el servidor). No incluye el motor embebido ni sus dependencias |
| `pandas` | Leer y preparar los CSV de `datos/` |
| `python-dotenv` | Cargar las variables de `.env` |
| `pytest` (solo desarrollo) | Pruebas automáticas de `tests/` |
| `markdown` (solo para el informe, con `uv run --with`) | Convertir `informe/informe.md` a HTML antes de imprimirlo a PDF |
| `matplotlib` (solo para las gráficas, con `uv run --with`) | Dibujar las gráficas de la comparación de las 8 configuraciones (`scripts/graficas_comparativa.py`) y de la búsqueda híbrida (`scripts/grafica_hibrida.py`) |

La primera instalación descarga `torch`, que es grande (cientos de MB): puede tardar varios minutos.

### 2. Modelo de embeddings local

| Modelo | Dimensión | Longitud máxima | Tamaño en disco |
|---|---|---|---|
| `intfloat/multilingual-e5-small` | 384 | 512 tokens | ~470 MB |

No hay que descargarlo a mano: `sentence-transformers` lo descarga de Hugging Face la primera vez que se usa y lo guarda en su caché, fuera del repositorio (por defecto, `~/.cache/huggingface`; en Windows, `C:\Users\<usuario>\.cache\huggingface`). Las ejecuciones siguientes lo reutilizan sin conexión.

### 3. Qdrant y Chroma

Se ejecutan en Docker con las imágenes oficiales, en versiones fijadas: `qdrant/qdrant:v1.20.3` (286 MB) y `chromadb/chroma:1.5.9` (826 MB), tamaños según `docker image ls`. Docker las descarga automáticamente la primera vez que se levantan los servicios. Cada uno guarda sus datos en un volumen propio (`aurum_qdrant_datos` y `aurum_chroma_datos`).

### 4. Variables de entorno

```bash
cp .env_template .env    # y rellenar los valores
```

| Variable | Obligatoria | Uso |
|---|---|---|
| `OPENAI_API_KEY` | Solo para la configuración de OpenAI | Calcular embeddings con `text-embedding-3-small`. Sin ella, la configuración local funciona igualmente |
| `AURUM_PROVEEDOR` | No | Proveedor de embeddings por defecto: `openai` o `local`. Sustituye al de `config.toml`; la opción `--proveedor` prevalece |
| `QDRANT_URL` | No | Dirección de Qdrant. Por defecto, la de `config.toml` (`http://localhost:6333`); en el modo 2 la fija `docker-compose.yml` |
| `AURUM_MOTOR` | No | Base de datos vectorial por defecto: `qdrant` o `chroma`. Sustituye a la de `config.toml`; la opción `--motor` prevalece |
| `CHROMA_URL` | No | Dirección de Chroma. Por defecto, la de `config.toml` (`http://localhost:8000`); en el modo 2 la fija `docker-compose.yml` |

## Caché de embeddings y control de costes

Calcular embeddings es la operación más cara del sistema: con OpenAI cuesta dinero por cada texto enviado, y en local consume minutos de CPU. Por eso los embeddings del catálogo se calculan **una sola vez por configuración** y se guardan en `cache/embeddings/`, una carpeta que no se versiona.

- **Ingestas repetidas sin coste.** Repetir la ingesta en Qdrant o en Chroma, o reconstruir la colección desde cero, lee los vectores de la caché en lugar de volver a llamar a la API. Las 4 configuraciones de Chroma se cargaron enteras desde la caché, sin ninguna llamada a OpenAI ni cálculo con el modelo local. Solo se pagan los textos que no estaban calculados.
- **Sin costes inesperados para el corrector.** El coste de OpenAI se paga una vez, en la primera ejecución; las siguientes no generan llamadas a la API para el catálogo.
- **Reproducibilidad.** La caché se identifica por modelo y por el texto codificado: si cambia el modelo o la forma de construir el texto, se calculan embeddings nuevos en lugar de reutilizar unos que ya no corresponden.

Para forzar un cálculo desde cero, basta con borrar `cache/embeddings/`.
