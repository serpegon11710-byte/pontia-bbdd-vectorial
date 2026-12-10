"""Operaciones sobre Qdrant: conexión, colecciones, ingesta idempotente, indexación y limpieza."""

from __future__ import annotations

import logging
import time

import numpy as np
import pandas as pd
from qdrant_client import QdrantClient, models

from aurum import config, datos

log = logging.getLogger(__name__)


class MotorNoDisponible(RuntimeError):
    """Qdrant no responde en la URL configurada."""


def conectar() -> QdrantClient:
    url = config.cargar()["qdrant"]["url"]
    cliente = QdrantClient(url=url, timeout=60)
    try:
        cliente.get_collections()
    except Exception as e:  # el SDK lanza distintos errores de red según el transporte
        raise MotorNoDisponible(f"Qdrant no responde en {url}. ¿Está levantado? (docker compose up -d). Detalle: {e}") from e
    return cliente


def crear_coleccion(cliente: QdrantClient, nombre: str, dimension: int, recrear: bool = False) -> None:
    """Crea la colección si no existe. Con `recrear`, la borra antes (reconstrucción desde cero)."""
    cfg = config.cargar()["qdrant"]
    if not nombre.startswith(cfg["prefijo_coleccion"] + "__"):
        raise ValueError(f"Solo se gestionan colecciones de la actividad ({cfg['prefijo_coleccion']}__*)")
    if cliente.collection_exists(nombre):
        if not recrear:
            dim_actual = cliente.get_collection(nombre).config.params.vectors.size
            if dim_actual != dimension:
                raise ValueError(f"{nombre} tiene dimensión {dim_actual} y el modelo produce {dimension}: hay que recrearla")
            return
        cliente.delete_collection(nombre)
    cliente.create_collection(
        collection_name=nombre,
        vectors_config=models.VectorParams(size=dimension, distance=models.Distance[cfg["distancia"].upper()]),
        hnsw_config=models.HnswConfigDiff(m=cfg["hnsw_m"], ef_construct=cfg["hnsw_ef_construct"]),
        optimizers_config=models.OptimizersConfigDiff(indexing_threshold=cfg["indexing_threshold_kb"]),
    )
    # Índices de payload: el filtro de marca y el de activos se resuelven dentro de la búsqueda.
    cliente.create_payload_index(nombre, "brand", models.PayloadSchemaType.KEYWORD)
    cliente.create_payload_index(nombre, "product_id", models.PayloadSchemaType.KEYWORD)
    cliente.create_payload_index(nombre, "active", models.PayloadSchemaType.BOOL)
    log.info("Colección %s creada (dim=%d)", nombre, dimension)


def ingestar(cliente: QdrantClient, nombre: str, productos: pd.DataFrame, vectores: np.ndarray) -> None:
    """Upsert por lotes con record_id como ID: repetirla no aumenta el número de puntos."""
    lote = config.cargar()["qdrant"]["lote_ingesta"]
    filas = productos.to_dict("records")
    for i in range(0, len(filas), lote):
        puntos = [
            models.PointStruct(id=f["record_id"], vector=vectores[i + j].tolist(), payload=datos.payload_producto(f))
            for j, f in enumerate(filas[i : i + lote])
        ]
        cliente.upsert(nombre, points=puntos, wait=True)
    log.info("Ingestados %d productos en %s", len(filas), nombre)


def esperar_indexacion(cliente: QdrantClient, nombre: str, esperados: int) -> dict:
    """Espera a que el recuento coincida y la colección esté indexada (estado green).

    Devuelve el estado observado. Si se agota el tiempo, lanza TimeoutError: la colección
    no debe aceptar consultas en un estado que no se ha verificado.
    """
    limite = time.monotonic() + config.cargar()["qdrant"]["espera_indexacion_s"]
    while True:
        info = cliente.get_collection(nombre)
        recuento = cliente.count(nombre, exact=True).count
        estado = {
            "coleccion": nombre,
            "estado": str(info.status.value if hasattr(info.status, "value") else info.status),
            "puntos": recuento,
            "esperados": esperados,
            "vectores_indexados": info.indexed_vectors_count,
            "segmentos": info.segments_count,
        }
        indexado = info.indexed_vectors_count is not None and info.indexed_vectors_count >= recuento
        if recuento == esperados and estado["estado"] == "green" and indexado:
            log.info("Colección lista: %s", estado)
            return estado
        if time.monotonic() > limite:
            raise TimeoutError(f"La colección no quedó lista a tiempo: {estado}")
        time.sleep(2)


def limpiar(cliente: QdrantClient, confirmar: bool = False) -> list[str]:
    """Borra las colecciones de la actividad (prefijo configurado). Desactivada salvo confirmación."""
    prefijo = config.cargar()["qdrant"]["prefijo_coleccion"] + "__"
    nombres = [c.name for c in cliente.get_collections().collections if c.name.startswith(prefijo)]
    if not confirmar:
        log.warning("Limpieza no confirmada: se borrarían %s", nombres)
        return []
    for n in nombres:
        cliente.delete_collection(n)
    return nombres
