# Integración continua (entrega 4, ampliada en la entrega 5)

Las pruebas automáticas de `tests/` se ejecutan en GitHub Actions en cada push a `main`, en cada pull request y a mano desde la pestaña *Actions* del repositorio. El estado de la última ejecución se ve en la insignia del README y en la pestaña *Actions*.

Workflow: [`.github/workflows/pruebas.yml`](../../.github/workflows/pruebas.yml).

## Qué hace

1. Levanta **Qdrant** como contenedor de servicio, con la misma versión que `docker-compose.yml` (`qdrant/qdrant:v1.20.3`).
2. Instala **uv** en la misma versión que el `Dockerfile` (0.11.20).
3. Instala las dependencias con `uv sync --locked`: Python según `.python-version` y las versiones exactas de `uv.lock`. Si `uv.lock` no está al día con `pyproject.toml`, el paso falla en lugar de resolver versiones nuevas.
4. Espera a que Qdrant responda en `/readyz` (hasta 60 s). Si no responde, el job falla antes de ejecutar las pruebas.
5. Ejecuta `python -m pytest` con el detalle de cada prueba y el motivo de las que se saltan (`-v -rs`).

## Decisiones

| Decisión | Motivo |
|---|---|
| Embedder falso en las pruebas | Ya lo usaban las pruebas desde la entrega 1: vectores deterministas a partir del hash del texto. En CI no hace falta la clave de OpenAI (no hay secretos en el repositorio) ni descargar el modelo local |
| Sin la carpeta `datos/` | Los datos de la actividad no se versionan. Las pruebas que leen el catálogo real se saltan si falta la carpeta; las demás usan productos inventados |
| Si Qdrant no responde, sus pruebas **terminan en error** en vez de saltarse | Qdrant es el motor de la aplicación. Si sus pruebas se saltaran, un contenedor caído o una dirección mal configurada darían un resultado correcto sin haber probado nada |
| Espera explícita a `/readyz` antes de `pytest` | El contenedor de servicio puede tardar unos segundos en aceptar conexiones; así un arranque lento no se confunde con un fallo de las pruebas |
| uv instalado con su script oficial y versión fija | La misma versión que el `Dockerfile`, sin depender de una acción de terceros |

## Pruebas antes de publicar el workflow (2026-12-10)

Se repitió en el equipo de desarrollo lo que hace el workflow, sobre una copia del repositorio con solo los ficheros versionados (sin `datos/`, `cache/` ni `.env`):

| Prueba | Resultado |
|---|---|
| `uv sync --locked` | Correcto: `uv.lock` está al día con `pyproject.toml` |
| `pytest -v -rs tests` con Qdrant levantado | 22 correctas y 2 saltadas: las dos de `tests/test_datos.py` que leen el catálogo real («Falta la carpeta datos/») |
| `pytest` con `QDRANT_URL` apuntando a un puerto sin servicio | Las 9 pruebas de Qdrant terminan en error y `pytest` devuelve 1: un motor caído hace fallar la ejecución en vez de darla por buena |

pytest informa de los fallos de un fixture como *errores* (no como pruebas fallidas); el efecto es el mismo: el código de salida es distinto de 0 y el job falla.

## Incidencias

**Primera ejecución en GitHub: `ModuleNotFoundError: No module named 'aurum'`.**

- **A quién afectó:** a la primera ejecución del workflow en GitHub Actions. No afecta a quien ejecuta las pruebas con la orden del README.
- **Qué pasó:** Qdrant arrancó y respondió, pero `pytest` no pudo cargar `tests/conftest.py` porque no encontraba el paquete `aurum`, y terminó con código 4 sin ejecutar ninguna prueba.
- **Causa:** el workflow llamaba al ejecutable `pytest` a secas, que no añade la raíz del repositorio a `sys.path`. La prueba previa en el equipo se hizo con `python -m pytest`, como indica el README, que sí la añade; por eso allí funcionó.
- **Solución:** el workflow usa `uv run python -m pytest`, la misma orden que el README.

## Ampliación con Chroma (entrega 5)

Con Chroma como segundo motor ([Chroma como segundo motor](entrega-05-chroma.md)), el workflow cambia así:

- Levanta también **Chroma** como contenedor de servicio (`chromadb/chroma:1.5.9`, la versión de `docker-compose.yml`) y espera a que responda en `/api/v2/heartbeat`, igual que con Qdrant.
- Ejecuta las pruebas **dos veces**, una con `AURUM_MOTOR=qdrant` y otra con `AURUM_MOTOR=chroma` (matriz `motor`). Los dos motores están levantados en ambas ejecuciones, así que las pruebas de los dos se ejecutan siempre.

La regla de la entrega 4 se generaliza al **motor seleccionado** (`AURUM_MOTOR` o, si no está definida, `[motor] por_defecto` de `config.toml`): si no responde, sus pruebas terminan en error; si el que no responde es el otro motor, sus pruebas se saltan. La regla está en `motor_no_disponible`, en `tests/conftest.py`.

**Pruebas antes de publicar (2026-12-11)**, en el equipo de desarrollo, con los 40 tests (aquí con la carpeta `datos/`, por eso no se salta ninguno):

| Caso | Resultado |
|---|---|
| `uv sync --locked` | Correcto |
| Motor por defecto (Qdrant), los dos motores levantados | 40 correctas |
| `AURUM_MOTOR=chroma`, los dos levantados | 40 correctas |
| `AURUM_MOTOR=chroma` y Chroma sin servicio (`CHROMA_URL` a un puerto cerrado) | Las 11 pruebas de Chroma terminan en error («chroma es el motor seleccionado y no responde») y `pytest` devuelve 1 |
| Motor por defecto (Qdrant) y Chroma sin servicio | Las 11 pruebas de Chroma se saltan («chroma no está levantado y no es el motor seleccionado»); 29 correctas y `pytest` devuelve 0 |
