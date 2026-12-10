"""Interfaz común de recuperación: consulta en texto → resultados normalizados.

Cada resultado incluye posicion, product_id, record_id, title, brand, color,
catalog_version y score. El score es la similitud coseno nativa de Qdrant
(más alto = más parecido); no se mezcla con distancias.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
from qdrant_client import QdrantClient, models

from aurum import config
from aurum.embeddings import Embedder


class ColeccionVacia(RuntimeError):
    """La colección no existe o no tiene puntos: no se puede buscar."""


@dataclass
class Resultado:
    posicion: int
    product_id: str
    record_id: str
    title: str | None
    brand: str | None
    color: str | None
    catalog_version: int | None
    score: float

    def dict(self) -> dict:
        return asdict(self)


def filtro(marca: str | None = None, solo_activos: bool = True) -> models.Filter | None:
    """Filtro que Qdrant aplica dentro de la búsqueda (no se filtra después en Python)."""
    condiciones = []
    if marca is not None:
        condiciones.append(models.FieldCondition(key="brand", match=models.MatchValue(value=marca)))
    if solo_activos:
        condiciones.append(models.FieldCondition(key="active", match=models.MatchValue(value=True)))
    return models.Filter(must=condiciones) if condiciones else None


def buscar_vector(
    cliente: QdrantClient,
    coleccion: str,
    vector: np.ndarray,
    top_k: int | None = None,
    marca: str | None = None,
    exacto: bool = False,
) -> list[Resultado]:
    """Búsqueda por vector. `exacto=True` recorre todos los puntos (oráculo sin ANN)."""
    cfg = config.cargar()
    top_k = top_k or cfg["busqueda"]["top_k"]
    if not cliente.collection_exists(coleccion) or cliente.count(coleccion, exact=True).count == 0:
        raise ColeccionVacia(f"La colección {coleccion} no existe o está vacía: ejecuta antes la ingesta.")
    respuesta = cliente.query_points(
        collection_name=coleccion,
        query=vector.tolist(),
        query_filter=filtro(marca),
        limit=top_k,
        with_payload=True,
        search_params=models.SearchParams(hnsw_ef=cfg["qdrant"]["hnsw_ef_busqueda"], exact=exacto),
    )
    return [
        Resultado(
            posicion=i + 1,
            product_id=p.payload.get("product_id"),
            record_id=str(p.id),
            title=p.payload.get("title"),
            brand=p.payload.get("brand"),
            color=p.payload.get("color"),
            catalog_version=p.payload.get("catalog_version"),
            score=float(p.score),
        )
        for i, p in enumerate(respuesta.points)
    ]


def buscar(
    cliente: QdrantClient,
    coleccion: str,
    embedder: Embedder,
    consulta: str,
    top_k: int | None = None,
    marca: str | None = None,
    exacto: bool = False,
) -> list[Resultado]:
    """Búsqueda semántica de una consulta en texto. Con `marca`, filtrada por la base de datos.

    Una lista vacía con `marca` indica que ningún producto activo cumple el filtro.
    """
    if not consulta or not consulta.strip():
        raise ValueError("La consulta está vacía")
    vector = embedder.codificar([consulta.strip()], tipo="consulta")[0]
    return buscar_vector(cliente, coleccion, vector, top_k=top_k, marca=marca, exacto=exacto)
