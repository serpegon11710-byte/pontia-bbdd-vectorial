# Instalación

El sistema tiene dos piezas:

- **Los motores vectoriales**, Qdrant, Chroma, PostgreSQL (con pgvector) y OpenSearch, que siempre se ejecutan en Docker.
- **La aplicación de Python** (`python -m aurum`), que hace la ingesta, la búsqueda y la evaluación. Puede ejecutarse en un contenedor o en el equipo.

| Opción | Aplicación | Qué necesita | Cuándo usarla |
|---|---|---|---|
| **1. Descargar la imagen** (preferida) | Contenedor con la imagen publicada en `ghcr.io` | Docker | Para ejecutar el sistema sin instalar Python ni construir nada |
| 2. Construir la imagen | Contenedor construido con el `Dockerfile` del repositorio | Docker | Para probar cambios en el código dentro del contenedor |
| 3. En el equipo | Entorno virtual de Python con uv | Docker, Python 3.13 y [uv](https://docs.astral.sh/uv/) | Para desarrollar |

Las tres usan los mismos datos (ver [Dónde van los datos](../prueba-docente.md#dónde-van-los-datos)), la misma configuración y la misma caché de embeddings.

## 1. Descargar la imagen

```bash
docker pull ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu
docker tag ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu aurum:cpu   # el nombre que usa docker-compose.yml
docker compose up -d                                                          # Qdrant, Chroma, PostgreSQL y OpenSearch
```

- **Contenido:** el código de `aurum/` y `scripts/`, `config.toml` y las dependencias, con `torch` para CPU. Ocupa 2,2 GB y es pública, así que se descarga sin iniciar sesión.
- **Con la etiqueta `aurum:cpu`**, `docker compose run --rm app …` usa la imagen descargada y no construye nada.

### A qué entrega pertenece la imagen

El código va dentro de la imagen; del repositorio solo se monta `config.toml`. Por eso la imagen tiene que ser de la misma entrega que el repositorio. La imagen lo dice en su label OCI `org.opencontainers.image.version`, que es la etiqueta de Git de la entrega con cuyo código se construyó (por ejemplo, `entrega-8-hibrida`):

```bash
docker image inspect aurum:cpu --format "{{json .Config.Labels}}"   # busca org.opencontainers.image.version
git describe --tags --abbrev=0                                      # la entrega del repositorio clonado
```

El primer comando muestra todos los labels de la imagen. Funciona igual en bash, cmd y PowerShell. La forma que extrae solo ese label, `--format '{{ index .Config.Labels "org.opencontainers.image.version" }}'`, falla en Windows PowerShell 5.1 (`function "org" not defined`), porque al pasar el argumento a `docker` quita las comillas dobles de dentro. En bash y en cmd funciona.

- **Si coinciden**, la imagen ejecuta el código del repositorio.
- **Las entregas que no cambian la aplicación no publican imagen nueva.** La imagen vale si es de la última entrega anterior que la cambió. Esa entrega se ve en la [bitácora](../desarrollo/README.md#entregas).
- **Si la imagen es de una entrega anterior que sí cambió el código** (por ejemplo, porque se descargó antes), hay que repetir `docker pull` y `docker tag`. Si la publicada sigue siendo anterior, se construye con la opción 2, que usa el código del repositorio.

### Imagen de esta entrega

La entrega 14 no cambia la aplicación, así que no publica imagen: se usa la de la entrega 12. `cpu` y `latest` son siempre la última imagen publicada. Se descarga por su etiqueta:

```bash
docker pull ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:entrega-12-opensearch
docker tag ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:entrega-12-opensearch aurum:cpu
```

## 2. Construir la imagen

```bash
docker compose up -d                # Qdrant, Chroma, PostgreSQL y OpenSearch
docker compose build app            # imagen aurum:cpu: unos 8 min la primera vez; segundos si solo cambia el código
```

La imagen tiene dos etapas sobre `python:3.13-slim`. En Linux, `torch` sale del índice de PyTorch para CPU, sin las bibliotecas de CUDA. Solo entra lo que permite la lista blanca de `.dockerignore`: ni `.env`, ni datos, ni caché.

## 3. Aplicación en el equipo

```bash
uv sync                             # Linux / macOS
.\uv-sync.ps1                       # Windows (ver «Scripts uv-*.ps1 en Windows»)
docker compose up -d                # Qdrant, Chroma, PostgreSQL y OpenSearch
```

`python` es el del entorno virtual (`.\.venv\Scripts\python.exe` en Windows, o con el entorno activado).

### Scripts `uv-*.ps1` en Windows

Las órdenes de referencia son las de `uv`. En Windows, las que instalan paquetes se lanzan con un script de la raíz del repositorio, **desde la propia raíz**:

| Orden de referencia | En Windows |
|---|---|
| `uv add paquete` | `.\uv-add.ps1 paquete` |
| `uv sync [opciones]` | `.\uv-sync.ps1 [opciones]` |
| `uv remove paquete` | `.\uv-remove.ps1 paquete` |
| `uv run …` | `.\uv-run.ps1 …` |
| `uv pip install …` | `.\uv-pip-install.ps1 …` |
| `uv pip sync requirements.txt` | `.\uv-pip-sync.ps1 requirements.txt` |

**Por qué.** `uv` guarda su caché en el perfil del usuario (`%LOCALAPPDATA%\uv\cache`, en la unidad `C:`). Si el repositorio está en otra unidad, la caché y el `.venv` quedan en unidades distintas: `uv` no puede crear *hardlinks* y copia cada paquete, lo que con `torch` supone más tiempo y espacio. Los scripts fijan `UV_CACHE_DIR` en `<unidad actual>\.uv-cache`, de modo que caché y entorno comparten unidad. En Linux, en macOS o con el repositorio en la unidad del perfil, se usan directamente las órdenes de `uv`.

**Salida redirigida.** Los scripts admiten redirigir su salida de errores (`*>`, `2>` o `2>&1`) y devuelven el código de salida de `uv`. En PowerShell 5.1, la primera línea de progreso de `uv` aparece con formato de error (`NativeCommandError`), pero es solo presentación.

### Dependencias de Python

Declaradas en `pyproject.toml` y fijadas en `uv.lock`:

| Paquete | Para qué se usa |
|---|---|
| `sentence-transformers` | Embeddings del modelo local; instala también `transformers` |
| `torch` | Motor de cálculo del modelo local. Se declara directamente para fijar su origen en Linux (índice de PyTorch para CPU); en Windows y macOS se instala la de PyPI, que ya es para CPU |
| `openai` | Embeddings con la API de OpenAI |
| `qdrant-client` | SDK nativo de Qdrant |
| `chromadb-client` | Cliente HTTP ligero de Chroma, sin el motor embebido |
| `psycopg[binary]` | Cliente de PostgreSQL |
| `opensearch-py` | Cliente de OpenSearch |
| `pandas` | Lectura de los CSV de `datos/` |
| `python-dotenv` | Carga de `.env` |
| `pytest` (solo desarrollo) | Pruebas automáticas de `tests/` |
| `markdown` (solo con `uv run --with`) | Generar el PDF del informe |
| `matplotlib` (solo con `uv run --with`) | Dibujar las gráficas del análisis |

La primera instalación descarga `torch`, de cientos de MB.

## Motores y modelo local

| Componente | Documento |
|---|---|
| Qdrant | [Instalar Qdrant](qdrant.md) |
| Chroma | [Instalar Chroma](chroma.md) |
| PostgreSQL (pgvector y pg_search) | [Instalar PostgreSQL](postgres.md) |
| OpenSearch | [Instalar OpenSearch](opensearch.md) |
| Modelo de embeddings local | [Instalar el modelo local](modelo-local.md) |

## Cómo se ejecutan las órdenes

Las órdenes son las mismas en las tres opciones; solo cambia cómo se lanzan:

| Opción | Forma |
|---|---|
| 1 y 2 (contenedor) | `docker compose run --rm app <orden> [opciones]` |
| 3 (equipo) | `python -m aurum <orden> [opciones]` |

| Orden | Qué hace |
|---|---|
| `ingestar` | Calcula los embeddings (con caché) e inserta el catálogo en el motor, con su texto para el BM25 de la búsqueda híbrida; espera a que el índice esté listo. `--recrear` borra la colección antes |
| `evaluar` | Métricas de desarrollo, baseline BM25, fidelidad del índice y latencia |
| `hibrido` | Evaluación de la búsqueda híbrida BM25 + vectores en cada entorno que admite el motor |
| `reordenar` | Evaluación de la reordenación con cross-encoder sobre cada búsqueda que admite el motor: calidad con cada modelo y tamaño de lista, y latencia sobre la búsqueda densa. `--modelos` y `--busquedas` limitan la ejecución, y lo ya evaluado con la misma configuración se conserva; `--repeticiones-latencia 0` evalúa solo la calidad |
| `buscar "<consulta>"` | Búsqueda de una consulta, con `--marca` opcional; `--modo densa\|hibrida` y `--bm25 aplicacion\|motor\|tsvector` cambian la búsqueda de `config.toml`, y `--reordenar` / `--no-reordenar`, la reordenación |
| `eventos` | Aplica `eventos_catalogo.csv` y verifica que cada cambio es visible, también en las búsquedas híbridas |
| `duplicados` | Calibra la regla de duplicados con desarrollo y decide las altas de evaluación |
| `resultados` | Genera los ficheros de resultados de búsqueda y de consultas filtradas: uno por cada búsqueda que admite el motor y, sin sufijo, el de la elegida en `config.toml` |
| `limpiar --confirmar` | Borra las colecciones de la actividad (sin `--confirmar` no borra nada) |

Opciones comunes: `--motor qdrant|chroma|postgres|opensearch`, `--proveedor openai|local` y `--muestra` (catálogo de 1.500 productos, para pruebas rápidas). `ingestar`, `evaluar`, `hibrido` y `reordenar` aceptan `--representaciones` (varias); el resto, `--representacion` (una). Ayuda: `--help`.

En contenedor:
- Se montan `datos/` (solo lectura), `cache/`, `resultados/` y `config.toml` (solo lectura) del repositorio. Los resultados quedan en el mismo sitio que en la opción 3, la caché se comparte entre opciones y los cambios en `config.toml` se aplican sin reconstruir la imagen.
- La aplicación llega a los motores como `http://qdrant:6333`, `http://chroma:8000`, `postgres:5432` y `http://opensearch:9200` (variables fijadas en `docker-compose.yml`).
- Sin argumentos, el contenedor muestra la ayuda.

## Parámetros de configuración

### Prioridad

Para el motor y el proveedor, cada nivel sustituye al anterior:

1. `config.toml`.
2. Variable de entorno (`AURUM_MOTOR`, `AURUM_PROVEEDOR`), en `.env` o con `-e` en Docker.
3. Opción de la orden (`--motor`, `--proveedor`).

Los valores que trae el repositorio son los de la configuración recomendada; su justificación y su transcripción están en [Conclusiones](../conclusiones.md). Se pueden cambiar: los resultados describirán entonces otra configuración.

### `config.toml`

| Sección | Parámetro | Significado |
|---|---|---|
| `[datos]` | `directorio`, `catalogo_completo`, `catalogo_muestra` | Carpeta de los datos y nombres de los dos catálogos |
| `[embeddings]` | `proveedor` | Proveedor por defecto: `openai` o `local` |
| | `modelo_openai`, `modelo_local` | Modelo de cada proveedor |
| | `lote` | Textos por petición a OpenAI o por lote de cálculo local |
| | `cache` | Fichero SQLite de la caché de embeddings |
| `[representacion]` | `comparadas` | Representaciones textuales que ingieren y evalúan `ingestar`, `evaluar` e `hibrido` por defecto: `titulo` (título y marca) y `completo` (campo `text` sin HTML) |
| | `final` | Representación de `eventos`, `duplicados`, `resultados` y `buscar`, y la que publica los ficheros oficiales de `resultados/` |
| `[motor]` | `por_defecto` | Motor por defecto: `qdrant`, `chroma`, `postgres` u `opensearch` |
| `[qdrant]` | `url` | Dirección de Qdrant (la sustituye `QDRANT_URL`) |
| | `prefijo_coleccion` | Prefijo de las colecciones; `limpiar` solo borra las que empiezan así. Chroma usa el mismo |
| | `distancia` | Métrica del índice (`Cosine`) |
| | `hnsw_m`, `hnsw_ef_construct`, `hnsw_ef_busqueda` | Parámetros del índice HNSW |
| | `indexing_threshold_kb` | Tamaño (KB de vectores) a partir del cual Qdrant construye el HNSW. Se aplica **a cada segmento**: con 1.000 KB, la muestra con el modelo local (4 segmentos de unos 576 KB) se quedaba sin índice |
| | `lote_ingesta` | Puntos por petición de inserción |
| | `espera_indexacion_s` | Segundos máximos de espera a que la colección quede indexada |
| `[chroma]` | `url` | Dirección de Chroma (la sustituye `CHROMA_URL`) |
| | `hnsw_m`, `hnsw_ef_construct`, `hnsw_ef_busqueda`, `lote_ingesta`, `espera_indexacion_s` | Igual que en Qdrant, con los mismos valores para que la comparación sea del motor y no del ajuste |
| `[postgres]` | `url` | Cadena de conexión de PostgreSQL (la sustituye `POSTGRES_URL`) |
| | `pg_search` | `true` usa pg_search si está instalado; `false` lo ignora, como en un servicio que no lo ofrece |
| | `hnsw_m`, `hnsw_ef_construct`, `hnsw_ef_busqueda`, `lote_ingesta` | Igual que en Qdrant |
| | `iterative_scan` | `hnsw.iterative_scan` de pgvector: `strict_order` (usado), `relaxed_order` u `off`. Con `off`, una búsqueda filtrada sobre el índice puede devolver menos resultados de los pedidos sin avisar ([Por motor](../analisis/por-motor.md#el-filtro-de-marca-en-postgresql)) |
| `[opensearch]` | `url` | Dirección de OpenSearch (la sustituye `OPENSEARCH_URL`) |
| | `hnsw_m`, `hnsw_ef_construct`, `hnsw_ef_busqueda`, `lote_ingesta`, `espera_indexacion_s` | Igual que en Qdrant; la espera es mayor (600 s) |
| `[busqueda]` | `top_k` | Resultados por defecto de `buscar` (`resultados` siempre genera 10) |
| | `modo` | Búsqueda de `buscar` y `resultados`, y la de las métricas principales de `evaluar`: `densa` (solo vectores) o `hibrida` (BM25 + vectores). La detección de duplicados usa siempre los vectores |
| `[hibrido]` | `bm25` | Dónde se calculan el BM25 y la fusión de la búsqueda híbrida: `aplicacion` (en Python, sobre el estado actual de la colección; todos los motores), `motor` (dentro de Qdrant, de OpenSearch o de PostgreSQL con pg_search; Chroma local no lo admite) o `tsvector` (búsqueda de texto de PostgreSQL) |
| | `idioma_motor` | Idioma de la raíz de las palabras del BM25 de Qdrant (stemmer Snowball, por ejemplo `spanish`); `ninguno` lo desactiva |
| | `k_rrf` | Constante `k` de la fusión RRF |
| | `barrido_k` | Valores de `k` que `hibrido` registra como sensibilidad |
| | `candidatos` | Candidatos de cada ranking antes de fusionar |
| `[reordenacion]` | `activa` | Si `buscar` reordena con cross-encoder los candidatos de la búsqueda (lo cambia `--reordenar`) |
| | `modelo` | Cross-encoder de `buscar` |
| | `comparados` | Cross-encoders que evalúa `reordenar` por defecto |
| | `candidatos` | Candidatos de la búsqueda que se reordenan antes de quedarse con los `top_k` |
| | `barrido_candidatos` | Tamaños de lista que `reordenar` registra como sensibilidad |
| | `max_longitud` | Tokens máximos del par (consulta, texto); lo que pasa se recorta |
| `[duplicados]` | `regla` | `score` (el top-1 es duplicado si su score supera el umbral) o `score_lexico` (además, entre candidatos casi empatados, elige el de título más parecido) |
| | `delta_lexico` | Distancia máxima al primero para que un candidato entre en el desempate de `score_lexico` |

El umbral de duplicados no se configura: `duplicados` lo calibra con `altas_desarrollo.csv` en cada ejecución.

### Variables de entorno

```bash
cp .env_template .env    # y rellenar los valores
```

| Variable | Obligatoria | Uso |
|---|---|---|
| `OPENAI_API_KEY` | Solo con el proveedor `openai` | Clave de la API de OpenAI |
| `AURUM_PROVEEDOR` | No | Sustituye a `[embeddings] proveedor` |
| `AURUM_MOTOR` | No | Sustituye a `[motor] por_defecto` |
| `QDRANT_URL` | No | Sustituye a `[qdrant] url` |
| `CHROMA_URL` | No | Sustituye a `[chroma] url` |
| `POSTGRES_URL` | No | Sustituye a `[postgres] url` |
| `OPENSEARCH_URL` | No | Sustituye a `[opensearch] url` |
| `AURUM_CONFIG` | No | Ruta de otro fichero de configuración, en lugar de `config.toml`. Permite probar otra configuración sin cambiar la recomendada |

### Caché de embeddings y costes

Calcular embeddings es la operación más cara: con OpenAI cuesta dinero por texto enviado, y en local, minutos de CPU. Por eso se guardan en `cache/embeddings/`, que no se versiona.

- **Cada texto se calcula una sola vez** por modelo. Repetir la ingesta, recrear la colección o cargar el mismo catálogo en otro motor lee los vectores de la caché, sin llamadas a la API.
- **La caché se identifica por modelo y por texto:** si cambia el modelo o la forma de construir el texto, se calculan vectores nuevos.
- **Para empezar de cero**, basta con borrar `cache/embeddings/`.

### Modelos de reordenación

Los cross-encoders no van dentro de la imagen: se descargan de Hugging Face la primera vez que se usan. El ligero ocupa unos 470 MB y el fuerte, unos 2,3 GB. En el equipo quedan en la caché de Hugging Face del usuario; en contenedor, en el volumen `aurum_huggingface`, el mismo que guarda el modelo local de embeddings, así que no se vuelven a descargar al recrear el contenedor. Sin reordenación (`[reordenacion] activa = false` y sin ejecutar `reordenar`) no se descarga ninguno.

## Pruebas automáticas

```bash
python -m pytest tests        # en el equipo (opción 3), con el motor seleccionado levantado
```

| Fichero | Qué comprueba |
|---|---|
| `tests/test_datos.py` | Limpieza del texto, política de nulos, representaciones y, con el catálogo real, identificadores únicos y estables |
| `tests/test_embeddings_y_metricas.py` | Lotes y normalización, caché de embeddings, rechazo de textos vacíos y métricas de ranking |
| `tests/test_qdrant.py`, `tests/test_chroma.py`, `tests/test_postgres.py`, `tests/test_opensearch.py` | En cada motor, con una colección temporal propia: ingesta idempotente, lotes, filtros de marca, mutaciones, formato de resultados, colección vacía y limpieza |
| `tests/test_config.py` | Variables `AURUM_PROVEEDOR`, `AURUM_MOTOR`, `CHROMA_URL`, `POSTGRES_URL` y `OPENSEARCH_URL`, incluidos los valores no válidos, y que la contraseña no salga en los informes |
| `tests/test_hibrido.py` | Fusión RRF |
| `tests/test_hibrido_motores.py` | Búsqueda híbrida en todos los entornos (BM25 en la aplicación en los cuatro motores; integrada en Qdrant, en OpenSearch y en PostgreSQL con pg_search y con `tsvector`): encuentra por palabra, respeta la marca, no devuelve inactivos y ve altas, cambios y bajas; Chroma da un error claro con el BM25 integrado |
| `tests/test_reordenacion.py` | Reordenación con un cross-encoder falso: orden por puntuación y recorte, título cuando falta el texto, reutilización de puntuaciones, búsqueda de base y conservación de resultados anteriores con la misma configuración |
| `tests/test_documentacion.py` | Enlaces relativos de los Markdown y transcripción de `config.toml` en [Conclusiones](../conclusiones.md) |

- Usan un embedder falso (vectores deterministas a partir del texto): no necesitan clave de OpenAI ni el modelo local.
- **El motor seleccionado tiene que estar levantado**: si no responde, sus pruebas terminan en error en vez de saltarse. Las del otro motor se saltan si no está levantado.
- Se saltan, además, las que leen el catálogo real si falta `datos/`, y la de la transcripción de `config.toml` fuera de GitHub Actions (en local, el fichero puede estar cambiado a propósito).
- GitHub Actions las ejecuta en cada push, una vez con cada motor seleccionado (`.github/workflows/pruebas.yml`).

## Tiempos de referencia

Equipo de desarrollo (i7-6700HQ, 16 GB), catálogo completo. Las pruebas no se hicieron en un sistema dedicado: las cifras son aproximadas y pueden variar por cargas ajenas.

`ingestar` con la caché llena se midió 5 veces por configuración (media y, entre paréntesis, mínimo y máximo; detalle en la [bitácora de la entrega 9](../desarrollo/entrega-09-mediciones-de-tiempo.md)). El resto de pasos son de una sola ejecución: PostgreSQL se midió en otra sesión, con la caché leyéndose más despacio: sus tiempos de ingesta no son comparables al detalle con los dos primeros. OpenSearch, en otra sesión posterior.

| Paso | Qdrant | Chroma | PostgreSQL | OpenSearch |
|---|---|---|---|---|
| `ingestar`, OpenAI, dos representaciones | ~8 min la primera vez (embeddings); con la caché, 3,1 min (2,4–4,4) | Con la caché, 3,3 min (2,5–3,9) | Con la caché, 4,5 min (3,8–5,0) | Con la caché, 6,2 min (5,2–6,7) |
| `ingestar`, modelo local, dos representaciones | ~13 min `titulo` + ~63 min `completo` la primera vez (CPU); con la caché, 3,0 min (2,1–5,2) | Con la caché, 3,9 min (3,4–4,6) | Con la caché, 2,7 min (2,6–2,9) | Con la caché, 3,5 min (3,0–4,0) |
| `evaluar` | 1,5 min | 6–8 min | No medido por separado | No medido por separado |
| `hibrido` | 1–1,5 min | 2–3 min | No medido por separado | No medido por separado |
| `eventos`, `duplicados`, `resultados` | De segundos a 2 min cada una | De 15 s a 2 min cada una | No medido por separado | No medido por separado |

## Fallos previsibles

| Síntoma | Causa y solución |
|---|---|
| `Qdrant`, `Chroma`, `PostgreSQL` u `OpenSearch no responde en …` | El motor no está levantado: `docker compose up -d` (con Docker arrancado). OpenSearch tarda alrededor de un minuto y medio en estar listo |
| `Falta OPENAI_API_KEY` u `OpenAI rechaza la clave` | Clave ausente, caducada o sin saldo en `.env`; o usar `--proveedor local` |
| `No se encuentra …\datos\…` | Falta la carpeta `datos/` ([Dónde van los datos](../prueba-docente.md#dónde-van-los-datos)) |
| `La colección … no existe o está vacía` | Ejecutar antes `ingestar` con el mismo motor, proveedor y representación |
| `La colección no quedó lista a tiempo` | El motor no terminó de indexar en `espera_indexacion_s`: repetir, o ampliar ese tiempo |
| `… tiene dimensión X y el modelo produce Y` | La colección se creó con otro modelo: `ingestar --recrear` |
| `… documentos … no tienen texto en la payload` | La colección se ingirió antes de la entrega 8, sin el texto que necesita el BM25: repetir `ingestar` (los embeddings salen de la caché) |
| `could not resize shared memory segment` al ingerir en PostgreSQL | El contenedor tiene poca memoria compartida: el servicio `postgres` de `docker-compose.yml` fija `shm_size: 1g` |
| `chroma no tiene búsqueda híbrida integrada en local` | `[hibrido] bm25 = "motor"` con Chroma: usar `aplicacion` o Qdrant |
