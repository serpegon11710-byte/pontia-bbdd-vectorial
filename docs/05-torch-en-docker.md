# Integrar torch en Docker

Proceso para ejecutar la aplicación de Python en un contenedor, con `torch` para CPU incluido y una opción para elegir el proveedor de embeddings (OpenAI o local). Corresponde a la entrega 2.

## 1. Objetivo

En la entrega 1, solo Qdrant corre en Docker: la aplicación necesita Python 3.13, uv y un entorno virtual en el equipo. En la entrega 2, la aplicación también va en un contenedor, de modo que para ejecutar el sistema completo solo hace falta Docker.

## 2. Decisiones

| Decisión | Elección | Motivo |
|---|---|---|
| Origen de `torch` en la imagen | Índice de PyTorch para CPU (`https://download.pytorch.org/whl/cpu`), solo en Linux | La `torch` de PyPI para Linux incluye las bibliotecas de CUDA (varios GB), que un contenedor sin GPU no usa. La imagen solo se ejecuta en Linux; en Windows y macOS la de PyPI ya es para CPU, así que el entorno local no cambia |
| Cómo se declara | `torch` como dependencia directa en `pyproject.toml`, con `[tool.uv.sources]` y el marcador `sys_platform == 'linux'` | uv solo aplica una fuente a las dependencias directas: `torch` llegaba como dependencia de `sentence-transformers`. `uv.lock` guarda las dos variantes y cada plataforma instala la suya |
| Imagen | Dos etapas sobre `python:3.13-slim`: la primera instala las dependencias con uv (`uv sync --frozen --no-dev`); la final copia solo el entorno | La capa de dependencias, la más pesada, se reutiliza mientras no cambien `pyproject.toml` ni `uv.lock`, aunque cambie el código. La imagen final no lleva uv ni pytest |
| Qué entra en la imagen | Lista blanca en `.dockerignore`: `aurum/`, `scripts/`, `config.toml`, `pyproject.toml` y `uv.lock` | Docker no lee `.gitignore`: sin la lista blanca, `.env` (con la clave), `datos/` o `cache/` podrían acabar dentro de una imagen publicable |
| Datos, caché y resultados | Se montan al ejecutar: `datos/` (solo lectura), `cache/` y `resultados/` del repositorio | Los datos son del docente y no se versionan; la caché de embeddings se comparte con el modo local (no se vuelve a pagar a OpenAI); los resultados quedan en el repositorio, igual que en la entrega 1 |
| Modelo local | En el volumen `aurum_huggingface` (`HF_HOME=/cache/huggingface`) | Se descarga la primera vez (~470 MB) y se conserva entre ejecuciones; la imagen no crece con él |
| Selección de proveedor | Variable `AURUM_PROVEEDOR` (`openai` o `local`), en `.env` o con `-e` | Cambia el proveedor por defecto de `config.toml` sin editarlo. La opción `--proveedor` de cada orden sigue funcionando y prevalece. Un valor no válido detiene la ejecución con un mensaje claro |
| Dirección de Qdrant | `QDRANT_URL=http://qdrant:6333`, fijada en `docker-compose.yml` | Dentro de la red de Docker, Qdrant es el servicio `qdrant`, no `localhost`. La variable ya existía en `aurum/config.py` |
| Servicio de la aplicación | Servicio `app` en `docker-compose.yml`, con el perfil `app` | `docker compose up -d` sigue levantando solo Qdrant, como en la entrega 1; la aplicación se ejecuta orden a orden con `docker compose run --rm app <orden>` |
| Usuario | Sin root (UID 1000, grupo 0) | Buena práctica: el proceso solo puede escribir en las carpetas que necesita |

El patrón (índice de PyTorch para CPU, dos etapas, lista blanca y modelos en un volumen) sigue el de otro proyecto propio con `torch` en Docker; aquí se simplifica porque no hace falta un modo editable ni variante con GPU.

## 3. Uso

```bash
docker compose up -d                                   # Qdrant
docker compose --profile app build                     # imagen aurum:cpu (la primera vez, varios minutos)
docker compose run --rm app ingestar --representaciones titulo completo
docker compose run --rm app evaluar --representaciones titulo completo
docker compose run --rm app eventos
docker compose run --rm app duplicados
docker compose run --rm app resultados

# Con el modelo local, sin clave de OpenAI:
docker compose run --rm -e AURUM_PROVEEDOR=local app ingestar --representaciones titulo
```

`docker compose run` construye la imagen si no existe. Sin argumentos, el contenedor muestra la ayuda de la aplicación.

## 4. Pruebas (2026-12-10, 16:30–17:03)

Se probó contra el Qdrant ya en marcha, con colecciones de prueba (`dockerprueba__*`) para no tocar las de la entrega 1.

### Prueba 1 — Dependencias y construcción de la imagen (16:30–16:38)

`uv lock` con el índice de PyTorch para CPU:

- `torch` queda en dos variantes: `2.15.0` de PyPI (Windows y macOS) y `2.15.0+cpu` del índice de PyTorch (Linux).
- Salen del lock 17 paquetes de CUDA (`nvidia-*`, `cuda-*`) y `triton`, que solo usaba la variante de Linux de PyPI.

`docker build -t aurum:cpu .`: 7,5 min la primera vez (la descarga de `torch`, 200 MB, y la instalación de 65 paquetes ocupan la mayor parte). Imagen resultante: **2,24 GB**. Al cambiar solo el código, la reconstrucción tarda 6 s: la capa de dependencias se reutiliza.

### Prueba 2 — La aplicación en el contenedor (16:37–16:40)

| # | Orden | Resultado |
|---|---|---|
| 1 | Sin argumentos | Muestra la ayuda (rc 0) |
| 2 | `ingestar --muestra --representaciones titulo` (OpenAI por defecto) | 1.500 productos ingeridos y colección `green` con todos los vectores indexados. Los embeddings salen de la caché montada: ninguna llamada a la API |
| 3 | `buscar ... "taladro sin cable"` con OpenAI | Top-3 de taladros sin cable |
| 4 | `AURUM_PROVEEDOR=local` + `ingestar --muestra ...` | Descarga el modelo al volumen `aurum_huggingface` (una sola vez) e ingiere los 1.500 productos; los embeddings locales también salen de la caché |
| 5 | `AURUM_PROVEEDOR=local` + `buscar ...` | Top-3 de taladros con el modelo local |
| 6 | `AURUM_PROVEEDOR=local` + `buscar --proveedor openai ...` | Resultado idéntico al de la prueba 3: la opción prevalece sobre la variable |
| 7 | `AURUM_PROVEEDOR=cohere` | Se detiene con «AURUM_PROVEEDOR debe ser 'openai' o 'local', no 'cohere'» (rc 1) |

La caché de embeddings es la misma carpeta `cache/` del modo local: lo calculado (o pagado) en un modo se reutiliza en el otro.

### Prueba 3 — Contenido de la imagen (17:01)

Inspección desde un contenedor:

- `/app` contiene solo `aurum/`, `scripts/` (sin `generar_informe.py`, que necesita un navegador), `config.toml` y `pyproject.toml`.
- No contiene `.env`, `tests/`, `docs/` ni el informe; `datos/`, `cache/` y `resultados/` están vacías (se montan al ejecutar).
- `torch 2.15.0+cpu`, sin CUDA.
- El proceso corre con UID 1000, sin root.

### Prueba 4 — Pruebas automáticas (17:01)

`pytest`: **24 de 24**. Son las 20 de la entrega 1 más 4 nuevas de `tests/test_config.py`: sin variable se usa el proveedor del fichero; `AURUM_PROVEEDOR` lo sustituye (sin distinguir mayúsculas ni espacios); un valor no válido detiene la ejecución con un mensaje claro.

### Incidencias

- **Trazas de Hugging Face.** La primera ejecución con el modelo local llenaba la salida con decenas de líneas de peticiones HTTP: la librería de Hugging Face usa un cliente (`httpx2`) cuyo registro no se silenciaba. Se limitó a avisos y errores, igual que el de OpenAI (`httpx`).
- **Hora de las trazas.** Dentro del contenedor, la hora de las trazas es UTC (una hora menos que en el equipo en invierno). No afecta a los resultados.
- **Aviso `HF_TOKEN`.** Hugging Face avisa de que las descargas sin token tienen un límite de peticiones más bajo. Para un único modelo público no hace falta token.
