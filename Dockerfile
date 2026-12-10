# Imagen de la aplicación de Aurum Market (entrega 2): el código de aurum/, sus dependencias
# y torch para CPU. Qdrant no va dentro: es otro contenedor (servicio qdrant de
# docker-compose.yml). La configuración (.env), los datos, la caché de embeddings y los
# resultados tampoco: se montan al ejecutar (servicio app de docker-compose.yml).
#
# Qué entra en el contexto lo decide .dockerignore (lista blanca).
#
# Dos etapas: «dependencias» instala el entorno de Python con uv; la imagen final copia
# solo ese entorno, sin uv.

FROM python:3.13-slim AS dependencias

COPY --from=ghcr.io/astral-sh/uv:0.11.20 /uv /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /app

# Solo pyproject.toml y uv.lock: esta capa (la más pesada, por torch) se reutiliza
# mientras no cambien, aunque cambie el código. En Linux, torch sale del índice de
# PyTorch para CPU (ver [tool.uv.sources] en pyproject.toml). Sin el grupo dev (pytest).
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project


FROM python:3.13-slim

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    HF_HOME=/cache/huggingface

WORKDIR /app

# Misma imagen base en las dos etapas: el entorno copiado apunta al mismo Python.
COPY --from=dependencias /opt/venv /opt/venv
COPY aurum ./aurum
COPY scripts ./scripts
COPY config.toml pyproject.toml ./

# Sin root. El proceso escribe en resultados/, cache/ y la caché de Hugging Face (el
# modelo local, ~470 MB, en un volumen para no descargarlo en cada ejecución).
RUN useradd --uid 1000 --gid 0 --create-home --home-dir /home/app \
        --shell /usr/sbin/nologin app \
    && mkdir -p /app/datos /app/resultados /app/cache /cache/huggingface \
    && chown -R 1000:0 /app /cache /home/app \
    && chmod -R g=u /app /cache /home/app
ENV HOME=/home/app
USER 1000:0

# La imagen ejecuta la línea de comandos de la aplicación: los argumentos son la orden
# (docker compose run --rm app ingestar ...). Sin argumentos, muestra la ayuda.
ENTRYPOINT ["python", "-m", "aurum"]
CMD ["--help"]
