"""Carga de la configuración (config.toml) y de las variables de entorno (.env)."""

from __future__ import annotations

import os
import tomllib
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent

# Valores de las claves añadidas en las entregas 8 y 10, para un config.toml anterior que no las
# tenga: el comportamiento es el de entonces (búsqueda densa, sin reordenación).
_POR_DEFECTO = {
    "busqueda": {"modo": "densa"},
    "hibrido": {"bm25": "aplicacion", "idioma_motor": "spanish"},
    "reordenacion": {
        "activa": False,
        "modelo": "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
        "comparados": ["cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", "BAAI/bge-reranker-v2-m3"],
        "candidatos": 50,
        "barrido_candidatos": [10, 20, 50],
        "max_longitud": 512,
    },
    # Entrega 11: un config.toml anterior funciona con PostgreSQL con estos valores.
    "postgres": {
        "url": "postgresql://aurum:aurum@localhost:5432/aurum",
        "pg_search": True,
        "hnsw_m": 16,
        "hnsw_ef_construct": 128,
        "hnsw_ef_busqueda": 128,
        "iterative_scan": "strict_order",
        "lote_ingesta": 256,
    },
    # Entrega 12: un config.toml anterior funciona con OpenSearch con estos valores.
    "opensearch": {
        "url": "http://localhost:9200",
        "hnsw_m": 16,
        "hnsw_ef_construct": 128,
        "hnsw_ef_busqueda": 128,
        "lote_ingesta": 256,
        "espera_indexacion_s": 600,
    },
}


@lru_cache(maxsize=1)
def cargar() -> dict:
    """Devuelve la configuración.

    Variables de entorno que sustituyen a valores del fichero: QDRANT_URL, CHROMA_URL,
    POSTGRES_URL y OPENSEARCH_URL (direcciones de los motores; en Docker, el nombre del servicio),
    AURUM_PROVEEDOR (proveedor de embeddings por defecto, "openai" o "local") y AURUM_MOTOR (base
    de datos por defecto, "qdrant", "chroma", "postgres" u "opensearch"). Las opciones --proveedor y --motor de cada
    orden prevalecen sobre las variables.
    """
    load_dotenv(RAIZ / ".env")
    ruta = Path(os.environ.get("AURUM_CONFIG", RAIZ / "config.toml"))
    with open(ruta, "rb") as f:
        cfg = tomllib.load(f)
    for seccion, valores in _POR_DEFECTO.items():
        for clave, valor in valores.items():
            cfg.setdefault(seccion, {}).setdefault(clave, valor)
    if os.environ.get("QDRANT_URL"):
        cfg["qdrant"]["url"] = os.environ["QDRANT_URL"]
    if os.environ.get("CHROMA_URL"):
        cfg["chroma"]["url"] = os.environ["CHROMA_URL"]
    if os.environ.get("POSTGRES_URL"):
        cfg["postgres"]["url"] = os.environ["POSTGRES_URL"]
    if os.environ.get("OPENSEARCH_URL"):
        cfg["opensearch"]["url"] = os.environ["OPENSEARCH_URL"]
    motor = os.environ.get("AURUM_MOTOR", "").strip().lower()
    if motor:
        if motor not in ("qdrant", "chroma", "postgres", "opensearch"):
            raise SystemExit(f"AURUM_MOTOR debe ser 'qdrant', 'chroma', 'postgres' u 'opensearch', no {motor!r}")
        cfg["motor"]["por_defecto"] = motor
    proveedor = os.environ.get("AURUM_PROVEEDOR", "").strip().lower()
    if proveedor:
        if proveedor not in ("openai", "local"):
            raise SystemExit(f"AURUM_PROVEEDOR debe ser 'openai' o 'local', no {proveedor!r}")
        cfg["embeddings"]["proveedor"] = proveedor
    return cfg


def ruta(relativa: str) -> Path:
    """Ruta absoluta a partir de una relativa a la raíz del repositorio."""
    return RAIZ / relativa


def nombre_coleccion(proveedor: str, representacion: str, muestra: bool = False) -> str:
    """Nombre de la colección de una configuración: aurum__openai__completo[__muestra]."""
    cfg = cargar()
    partes = [cfg["qdrant"]["prefijo_coleccion"], proveedor, representacion]
    if muestra:
        partes.append("muestra")
    return "__".join(partes)
