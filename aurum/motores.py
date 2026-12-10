"""Motores de base de datos vectorial con una interfaz común: Qdrant y Chroma.

Las órdenes (aurum/ordenes.py) trabajan con un `Motor`, sin saber cuál es. Así se repite el
mismo protocolo (ingesta, evaluación, eventos, duplicados y resultados) con los mismos
vectores en las dos bases de datos, y las diferencias medidas son del motor.

- Qdrant: delega en aurum/almacen.py y aurum/busqueda.py (el código de las entregas 1 a 3).
- Chroma: servidor en Docker al que se accede por HTTP con `chromadb-client`, igual que a
  Qdrant, para que la latencia de los dos incluya la misma llamada de red local.
"""

from __future__ import annotations

import logging
import time
import uuid
from urllib.parse import urlparse

import numpy as np
import pandas as pd

from aurum import almacen, busqueda, config, datos
from aurum.busqueda import ColeccionVacia, Resultado

log = logging.getLogger(__name__)

MOTORES = ("qdrant", "chroma")


class Motor:
    """Operaciones que usan las órdenes. Los identificadores son los record_id del catálogo."""

    nombre: str

    def crear_coleccion(self, coleccion: str, dimension: int, recrear: bool = False) -> None: ...
    def ingestar(self, coleccion: str, productos: pd.DataFrame, vectores: np.ndarray) -> None: ...
    def esperar_indexacion(self, coleccion: str, esperados: int) -> dict: ...
    def existe(self, coleccion: str) -> bool: ...
    def contar(self, coleccion: str) -> int: ...
    def leer(self, coleccion: str, ids: list[str]) -> dict[str, dict]: ...
    def upsert(self, coleccion: str, record_id: str, vector: np.ndarray, payload: dict) -> None: ...
    def borrar(self, coleccion: str, record_id: str) -> None: ...
    def buscar_vector(self, coleccion: str, vector: np.ndarray, top_k: int, marca: str | None = None, exacto: bool = False) -> list[Resultado]: ...
    def limpiar(self, confirmar: bool = False) -> list[str]: ...
    def entorno(self) -> dict: ...
    def parametros_indice(self) -> dict: ...

    # Texto para los informes: qué mide la latencia y cómo se confirman las escrituras.
    que_mide_latencia: str = ""
    nota_escrituras: str = ""

    def buscar(self, coleccion: str, embedder, consulta: str, top_k: int | None = None, marca: str | None = None) -> list[Resultado]:
        if not consulta or not consulta.strip():
            raise ValueError("La consulta está vacía")
        vector = embedder.codificar([consulta.strip()], tipo="consulta")[0]
        return self.buscar_vector(coleccion, vector, top_k or config.cargar()["busqueda"]["top_k"], marca=marca)


# --------------------------------------------------------------------------- Qdrant


class MotorQdrant(Motor):
    nombre = "qdrant"
    que_mide_latencia = "query_points en Qdrant con el vector ya calculado (sin el embedding de la consulta)"
    nota_escrituras = "upsert y delete se envían con wait=True: Qdrant confirma tras aplicar la operación; las lecturas se repiten hasta 10 s antes de declarar un fallo"

    def __init__(self):
        from qdrant_client import models

        self._models = models
        self.cliente = almacen.conectar()

    def crear_coleccion(self, coleccion, dimension, recrear=False):
        almacen.crear_coleccion(self.cliente, coleccion, dimension, recrear=recrear)

    def ingestar(self, coleccion, productos, vectores):
        almacen.ingestar(self.cliente, coleccion, productos, vectores)

    def esperar_indexacion(self, coleccion, esperados):
        return almacen.esperar_indexacion(self.cliente, coleccion, esperados)

    def existe(self, coleccion):
        return self.cliente.collection_exists(coleccion)

    def contar(self, coleccion):
        return self.cliente.count(coleccion, exact=True).count

    def leer(self, coleccion, ids):
        # Qdrant devuelve los UUID normalizados: se devuelven con el identificador tal como se pidió.
        pedidos = {str(uuid.UUID(i)): i for i in ids}
        return {pedidos.get(str(p.id), str(p.id)): p.payload for p in self.cliente.retrieve(coleccion, ids=ids, with_payload=True)}

    def upsert(self, coleccion, record_id, vector, payload):
        m = self._models
        self.cliente.upsert(coleccion, points=[m.PointStruct(id=record_id, vector=vector.tolist(), payload=payload)], wait=True)

    def borrar(self, coleccion, record_id):
        m = self._models
        self.cliente.delete(coleccion, points_selector=m.PointIdsList(points=[record_id]), wait=True)

    def buscar_vector(self, coleccion, vector, top_k, marca=None, exacto=False):
        return busqueda.buscar_vector(self.cliente, coleccion, vector, top_k, marca=marca, exacto=exacto)

    def limpiar(self, confirmar=False):
        return almacen.limpiar(self.cliente, confirmar=confirmar)

    def entorno(self):
        import qdrant_client

        return {"motor": "qdrant", "qdrant_client": getattr(qdrant_client, "__version__", None), "qdrant_url": config.cargar()["qdrant"]["url"]}

    def parametros_indice(self):
        cfg = config.cargar()["qdrant"]
        return {"tipo": "HNSW", "distancia": cfg["distancia"], **{k: cfg[k] for k in ["hnsw_m", "hnsw_ef_construct", "hnsw_ef_busqueda"]}}


# --------------------------------------------------------------------------- Chroma


def _metadatos(payload: dict) -> dict:
    """Chroma no admite valores nulos en los metadatos: los ausentes no se guardan."""
    return {k: v for k, v in payload.items() if v is not None}


def _payload(metadatos: dict | None) -> dict:
    """Vuelve a la forma de la payload de Qdrant: las claves ausentes valen None."""
    m = metadatos or {}
    return {k: m.get(k) for k in ["product_id", "title", "brand", "color", "locale", "catalog_version", "active"]}


def _donde(marca: str | None, solo_activos: bool = True) -> dict | None:
    """Filtro `where` de Chroma: se aplica dentro de la búsqueda, como el de Qdrant."""
    condiciones = []
    if marca is not None:
        condiciones.append({"brand": marca})
    if solo_activos:
        condiciones.append({"active": True})
    if not condiciones:
        return None
    return condiciones[0] if len(condiciones) == 1 else {"$and": condiciones}


class MotorChroma(Motor):
    nombre = "chroma"
    que_mide_latencia = "query en Chroma (servidor en Docker, por HTTP) con el vector ya calculado (sin el embedding de la consulta)"
    nota_escrituras = "Chroma no tiene un equivalente de wait=True: upsert y delete devuelven al aplicarse; las lecturas se repiten hasta 10 s antes de declarar un fallo"

    def __init__(self):
        import chromadb

        self._chromadb = chromadb
        url = config.cargar()["chroma"]["url"]
        u = urlparse(url)
        try:
            self.cliente = chromadb.HttpClient(host=u.hostname, port=u.port or 8000, ssl=u.scheme == "https")
            self.cliente.heartbeat()
        except Exception as e:  # el cliente lanza distintos errores de red
            raise almacen.MotorNoDisponible(f"Chroma no responde en {url}. ¿Está levantado? (docker compose up -d). Detalle: {e}") from e
        # Matrices para la búsqueda exacta (oráculo), por colección; se invalidan al escribir.
        self._matrices: dict[str, tuple[np.ndarray, list[dict]]] = {}

    def _col(self, coleccion):
        return self.cliente.get_collection(coleccion)

    def crear_coleccion(self, coleccion, dimension, recrear=False):
        cfg = config.cargar()
        prefijo = cfg["qdrant"]["prefijo_coleccion"] + "__"
        if not coleccion.startswith(prefijo):
            raise ValueError(f"Solo se gestionan colecciones de la actividad ({prefijo}*)")
        self._matrices.pop(coleccion, None)
        if self.existe(coleccion):
            if not recrear:
                dim_actual = self._dimension(coleccion)
                if dim_actual is not None and dim_actual != dimension:
                    raise ValueError(f"{coleccion} tiene dimensión {dim_actual} y el modelo produce {dimension}: hay que recrearla")
                return
            self.cliente.delete_collection(coleccion)
        c = cfg["chroma"]
        self.cliente.create_collection(
            name=coleccion,
            configuration={"hnsw": {"space": "cosine", "max_neighbors": c["hnsw_m"], "ef_construction": c["hnsw_ef_construct"], "ef_search": c["hnsw_ef_busqueda"]}},
            metadata={"dimension": dimension},
        )
        log.info("Colección %s creada en Chroma (dim=%d)", coleccion, dimension)

    def _dimension(self, coleccion) -> int | None:
        meta = self._col(coleccion).metadata or {}
        return meta.get("dimension")

    def ingestar(self, coleccion, productos, vectores):
        self._matrices.pop(coleccion, None)
        lote = config.cargar()["chroma"]["lote_ingesta"]
        col = self._col(coleccion)
        filas = productos.to_dict("records")
        for i in range(0, len(filas), lote):
            trozo = filas[i : i + lote]
            col.upsert(
                ids=[f["record_id"] for f in trozo],
                embeddings=[vectores[i + j].tolist() for j in range(len(trozo))],
                metadatas=[_metadatos(datos.payload_producto(f)) for f in trozo],
            )
        log.info("Ingestados %d productos en %s (Chroma)", len(filas), coleccion)

    def esperar_indexacion(self, coleccion, esperados):
        """Chroma no expone un estado de indexación como el «green» de Qdrant: se espera al recuento."""
        limite = time.monotonic() + config.cargar()["chroma"]["espera_indexacion_s"]
        while True:
            recuento = self.contar(coleccion)
            estado = {"coleccion": coleccion, "puntos": recuento, "esperados": esperados, "nota": "Chroma no expone estado de indexación; se comprueba el recuento"}
            if recuento == esperados:
                log.info("Colección lista: %s", estado)
                return estado
            if time.monotonic() > limite:
                raise TimeoutError(f"La colección no quedó lista a tiempo: {estado}")
            time.sleep(2)

    def existe(self, coleccion):
        return coleccion in self._nombres()

    def _nombres(self) -> list[str]:
        return [getattr(c, "name", c) for c in self.cliente.list_collections()]

    def contar(self, coleccion):
        return self._col(coleccion).count()

    def leer(self, coleccion, ids):
        r = self._col(coleccion).get(ids=ids, include=["metadatas"])
        return {i: _payload(m) for i, m in zip(r["ids"], r["metadatas"])}

    def upsert(self, coleccion, record_id, vector, payload):
        self._matrices.pop(coleccion, None)
        self._col(coleccion).upsert(ids=[record_id], embeddings=[vector.tolist()], metadatas=[_metadatos(payload)])

    def borrar(self, coleccion, record_id):
        self._matrices.pop(coleccion, None)
        self._col(coleccion).delete(ids=[record_id])

    def _matriz(self, coleccion) -> tuple[np.ndarray, list[dict]]:
        """Todos los vectores (normalizados) y metadatos de la colección, leídos por páginas."""
        if coleccion not in self._matrices:
            col = self._col(coleccion)
            ids, vecs, metas = [], [], []
            pagina = 1000
            for desde in range(0, col.count(), pagina):
                r = col.get(include=["embeddings", "metadatas"], limit=pagina, offset=desde)
                ids += r["ids"]
                vecs.append(np.asarray(r["embeddings"], dtype=np.float32))
                metas += [{"record_id": i, **_payload(m)} for i, m in zip(r["ids"], r["metadatas"])]
            m = np.vstack(vecs) if vecs else np.zeros((0, 1), dtype=np.float32)
            m /= np.linalg.norm(m, axis=1, keepdims=True).clip(min=1e-12)
            self._matrices[coleccion] = (m, metas)
        return self._matrices[coleccion]

    def buscar_vector(self, coleccion, vector, top_k, marca=None, exacto=False):
        if not self.existe(coleccion) or self.contar(coleccion) == 0:
            raise ColeccionVacia(f"La colección {coleccion} no existe o está vacía: ejecuta antes la ingesta.")
        if exacto:
            return self._buscar_exacto(coleccion, vector, top_k, marca)
        r = self._col(coleccion).query(query_embeddings=[vector.tolist()], n_results=top_k, where=_donde(marca), include=["metadatas", "distances"])
        ids, metas, dist = r["ids"][0], r["metadatas"][0], r["distances"][0]
        return [
            # Chroma devuelve la distancia coseno (1 - similitud); se pasa a similitud, como el score de Qdrant.
            Resultado(posicion=k + 1, record_id=i, score=float(1 - d), **{c: _payload(m)[c] for c in ["product_id", "title", "brand", "color", "catalog_version"]})
            for k, (i, m, d) in enumerate(zip(ids, metas, dist))
        ]

    def _buscar_exacto(self, coleccion, vector, top_k, marca):
        """Oráculo sin índice: similitud coseno con todos los vectores, con el mismo filtro."""
        m, metas = self._matriz(coleccion)
        q = np.asarray(vector, dtype=np.float32)
        q = q / max(float(np.linalg.norm(q)), 1e-12)
        sim = m @ q
        validos = np.array([(x["active"] is True) and (marca is None or x["brand"] == marca) for x in metas], dtype=bool)
        sim = np.where(validos, sim, -np.inf)
        orden = [i for i in np.argsort(-sim)[:top_k] if np.isfinite(sim[i])]
        return [
            Resultado(posicion=k + 1, record_id=metas[i]["record_id"], score=float(sim[i]), **{c: metas[i][c] for c in ["product_id", "title", "brand", "color", "catalog_version"]})
            for k, i in enumerate(orden)
        ]

    def limpiar(self, confirmar=False):
        prefijo = config.cargar()["qdrant"]["prefijo_coleccion"] + "__"
        nombres = [n for n in self._nombres() if n.startswith(prefijo)]
        if not confirmar:
            log.warning("Limpieza no confirmada: se borrarían de Chroma %s", nombres)
            return []
        for n in nombres:
            self.cliente.delete_collection(n)
        return nombres

    def entorno(self):
        import importlib.metadata as md

        try:
            version_servidor = self.cliente.get_version()
        except Exception:
            version_servidor = None
        return {
            "motor": "chroma",
            "chromadb_client": md.version("chromadb-client"),
            "chroma_servidor": version_servidor,
            "chroma_url": config.cargar()["chroma"]["url"],
        }

    def parametros_indice(self):
        c = config.cargar()["chroma"]
        return {"tipo": "HNSW", "distancia": "cosine", **{k: c[k] for k in ["hnsw_m", "hnsw_ef_construct", "hnsw_ef_busqueda"]}}


def crear(nombre: str | None = None) -> Motor:
    nombre = nombre or config.cargar()["motor"]["por_defecto"]
    if nombre == "qdrant":
        return MotorQdrant()
    if nombre == "chroma":
        return MotorChroma()
    raise ValueError(f"Motor desconocido: {nombre!r} (opciones: {', '.join(MOTORES)})")
