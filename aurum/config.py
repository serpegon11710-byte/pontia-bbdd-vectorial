"""Carga de la configuración (config.toml) y de las variables de entorno (.env)."""

from __future__ import annotations

import os
import tomllib
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent


@lru_cache(maxsize=1)
def cargar() -> dict:
    """Devuelve la configuración.

    Dos variables de entorno sustituyen a valores del fichero: QDRANT_URL (dirección de
    Qdrant; en Docker, el nombre del servicio) y AURUM_PROVEEDOR (proveedor de embeddings
    por defecto, "openai" o "local"). La opción --proveedor de cada orden prevalece sobre
    AURUM_PROVEEDOR.
    """
    load_dotenv(RAIZ / ".env")
    ruta = Path(os.environ.get("AURUM_CONFIG", RAIZ / "config.toml"))
    with open(ruta, "rb") as f:
        cfg = tomllib.load(f)
    if os.environ.get("QDRANT_URL"):
        cfg["qdrant"]["url"] = os.environ["QDRANT_URL"]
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
