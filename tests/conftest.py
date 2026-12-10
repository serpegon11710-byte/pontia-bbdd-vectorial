"""Utilidades comunes de las pruebas: embedder falso (sin API ni torch) y colección temporal en Qdrant."""

from __future__ import annotations

import hashlib
import uuid

import numpy as np
import pandas as pd
import pytest

from aurum import almacen, config
from aurum.embeddings import CacheEmbeddings, Embedder


class EmbedderFalso(Embedder):
    """Vectores deterministas a partir del hash del texto: reproducibles y sin coste."""

    proveedor = "falso"
    modelo = "falso-16"
    dimension = 16

    def __init__(self, cache: CacheEmbeddings, lote: int = 4):
        super().__init__(cache, lote)
        self.lotes: list[int] = []

    def _calcular(self, textos: list[str], tipo: str) -> np.ndarray:
        self.lotes.append(len(textos))
        semillas = [int(hashlib.sha256(t.encode()).hexdigest()[:8], 16) for t in textos]
        return np.vstack([np.random.default_rng(s).normal(size=self.dimension) for s in semillas]).astype(np.float32)


@pytest.fixture
def embedder(tmp_path) -> EmbedderFalso:
    return EmbedderFalso(CacheEmbeddings(tmp_path / "cache.sqlite"))


def productos_falsos(n: int = 20) -> pd.DataFrame:
    marcas = ["NIKE", "Apple", None]
    filas = []
    for i in range(n):
        pid = f"TEST-{i:03d}"
        filas.append(
            {
                "record_id": str(uuid.uuid5(uuid.NAMESPACE_URL, pid)),
                "product_id": pid,
                "title": f"Producto de prueba {i}",
                "brand": marcas[i % 3],
                "color": None,
                "locale": "es",
                "text": f"Producto de prueba {i}. Descripción <b>{i}</b>",
                "catalog_version": "1",
                "active": "True",
            }
        )
    return pd.DataFrame(filas)


def motor_no_disponible(nombre: str, error: Exception):
    """Regla para un motor que no responde: si es el seleccionado (AURUM_MOTOR o config.toml),
    sus pruebas terminan en error, para que un motor caído no dé un resultado correcto sin haber
    probado nada; si es el otro motor, se saltan."""
    if config.cargar()["motor"]["por_defecto"] == nombre:
        pytest.fail(f"{nombre} es el motor seleccionado y no responde: {error}")
    pytest.skip(f"{nombre} no está levantado y no es el motor seleccionado")


@pytest.fixture
def qdrant():
    try:
        return almacen.conectar()
    except almacen.MotorNoDisponible as e:
        motor_no_disponible("qdrant", e)


@pytest.fixture
def coleccion(qdrant):
    """Colección temporal con el prefijo de la actividad; se borra al terminar."""
    nombre = f"{config.cargar()['qdrant']['prefijo_coleccion']}__test__{uuid.uuid4().hex[:8]}"
    yield nombre
    if qdrant.collection_exists(nombre):
        qdrant.delete_collection(nombre)
