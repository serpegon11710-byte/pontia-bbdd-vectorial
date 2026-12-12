"""Motores de base de datos vectorial con una interfaz común: Qdrant, Chroma, PostgreSQL y OpenSearch.

Las órdenes (aurum/ordenes.py) trabajan con un `Motor`, sin saber cuál es. Así se repite el
mismo protocolo (ingesta, evaluación, eventos, duplicados y resultados) con los mismos
vectores en todas las bases de datos, y las diferencias medidas son del motor.

- Qdrant: delega en aurum/almacen.py y aurum/busqueda.py (el código de las entregas 1 a 3).
- Chroma: servidor en Docker al que se accede por HTTP con `chromadb-client`, igual que a
  Qdrant, para que la latencia de los dos incluya la misma llamada de red local.
- PostgreSQL (entrega 11): pgvector para los vectores y, si está instalado, pg_search (ParadeDB)
  para el BM25. Servidor en Docker al que se accede con `psycopg`.
- OpenSearch (entrega 12): en aurum/motor_opensearch.py. Servidor en Docker, por HTTP.

Búsqueda híbrida (entrega 8, ver aurum/hibrido.py): `buscar_hibrido` con el BM25 en la
aplicación funciona en todos los motores. Integrada en el motor (`bm25_motor`): en Qdrant,
"motor"; en PostgreSQL, "motor" (pg_search) y "tsvector" (búsqueda de texto de PostgreSQL);
en OpenSearch, "motor".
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
from aurum.hibrido import BM25_MODOS, IndiceLexico, rrf

log = logging.getLogger(__name__)

MOTORES = ("qdrant", "chroma", "postgres", "opensearch")
CAMPOS = ["product_id", "title", "brand", "color", "catalog_version"]


class NoDisponibleEnMotor(RuntimeError):
    """La operación no existe en este motor (por ejemplo, la búsqueda híbrida integrada en Chroma local)."""


class Motor:
    """Operaciones que usan las órdenes. Los identificadores son los record_id del catálogo."""

    nombre: str

    def crear_coleccion(self, coleccion: str, dimension: int, recrear: bool = False) -> None: ...
    def ingestar(self, coleccion: str, productos: pd.DataFrame, vectores: np.ndarray, textos: list[str] | None = None) -> None: ...
    def esperar_indexacion(self, coleccion: str, esperados: int) -> dict: ...
    def existe(self, coleccion: str) -> bool: ...
    def contar(self, coleccion: str) -> int: ...
    def leer(self, coleccion: str, ids: list[str]) -> dict[str, dict]: ...
    def documentos(self, coleccion: str) -> list[dict]: ...
    def textos(self, coleccion: str, ids: list[str]) -> dict[str, str | None]: ...
    def upsert(self, coleccion: str, record_id: str, vector: np.ndarray, payload: dict) -> None: ...
    def borrar(self, coleccion: str, record_id: str) -> None: ...
    def buscar_vector(self, coleccion: str, vector: np.ndarray, top_k: int, marca: str | None = None, exacto: bool = False) -> list[Resultado]: ...
    def borrar_coleccion(self, coleccion: str) -> None: ...
    def limpiar(self, confirmar: bool = False) -> list[str]: ...
    def entorno(self) -> dict: ...
    def parametros_indice(self) -> dict: ...

    # Texto para los informes: qué mide la latencia y cómo se confirman las escrituras.
    que_mide_latencia: str = ""
    nota_escrituras: str = ""
    # Búsquedas de texto integradas en el motor (valores de [hibrido] bm25 además de "aplicacion"),
    # con la descripción de cada una para los informes.
    bm25_motor: tuple[str, ...] = ()
    descripcion_bm25: dict[str, str] = {}

    @property
    def bm25_integrado(self) -> bool:
        """¿Tiene el motor BM25 y fusión integrados (búsqueda híbrida con [hibrido] bm25 = "motor")?"""
        return "motor" in self.bm25_motor

    def modos_bm25(self) -> list[str]:
        """Valores de [hibrido] bm25 que admite este motor: siempre "aplicacion" y los integrados."""
        return ["aplicacion", *self.bm25_motor]

    def variantes_busqueda(self) -> list[tuple[str, str, str | None]]:
        """(etiqueta, modo, bm25) de las búsquedas que admite este motor."""
        return [("densa", "densa", None)] + [(f"hibrida-{m}", "hibrida", m) for m in self.modos_bm25()]

    # ------------------------------------------------------------------ búsqueda

    def buscar(
        self,
        coleccion: str,
        embedder,
        consulta: str,
        top_k: int | None = None,
        marca: str | None = None,
        modo: str | None = None,
        bm25: str | None = None,
        reordenar: bool | None = None,
    ) -> list[Resultado]:
        """Búsqueda de una consulta en texto. Sin `modo`, `bm25` ni `reordenar`, los de config.toml
        ([busqueda] modo, [hibrido] bm25 y [reordenacion] activa). Con reordenación, la primera
        etapa trae [reordenacion] candidatos y el cross-encoder deja los `top_k` mejores."""
        if not consulta or not consulta.strip():
            raise ValueError("La consulta está vacía")
        cfg = config.cargar()
        top_k = top_k or cfg["busqueda"]["top_k"]
        modo = modo or cfg["busqueda"]["modo"]
        activa = cfg["reordenacion"]["activa"] if reordenar is None else reordenar
        n = max(top_k, cfg["reordenacion"]["candidatos"]) if activa else top_k
        vector = embedder.codificar([consulta.strip()], tipo="consulta")[0]
        if modo == "densa":
            candidatos = self.buscar_vector(coleccion, vector, n, marca=marca)
        elif modo == "hibrida":
            candidatos = self.buscar_hibrido(coleccion, vector, consulta.strip(), n, marca=marca, bm25=bm25)
        else:
            raise ValueError(f"[busqueda] modo desconocido: {modo!r} (opciones: densa, hibrida)")
        if not activa:
            return candidatos
        from aurum import reordenacion

        return reordenacion.reordenar(self, coleccion, consulta.strip(), candidatos, top_k)

    # ------------------------------------------------------------------ híbrida

    def _indices(self) -> dict[str, IndiceLexico]:
        if not hasattr(self, "_indices_lexicos"):
            self._indices_lexicos: dict[str, IndiceLexico] = {}
        return self._indices_lexicos

    def _invalidar(self, coleccion: str) -> None:
        """Toda escritura de la aplicación invalida su índice BM25: se reconstruye en la siguiente búsqueda."""
        self._indices().pop(coleccion, None)

    def indice_lexico(self, coleccion: str) -> IndiceLexico:
        """BM25 de la aplicación sobre el estado actual de la colección (se lee una vez y se guarda)."""
        indices = self._indices()
        if coleccion not in indices:
            t0 = time.perf_counter()
            indices[coleccion] = IndiceLexico(self.documentos(coleccion))
            ind = indices[coleccion]
            log.info("Índice BM25 de la aplicación para %s: %d documentos en %.1f s", coleccion, len(ind), time.perf_counter() - t0)
            if ind.sin_texto:
                log.warning("%d documentos de %s no tienen texto en la payload: vuelve a ejecutar la ingesta", ind.sin_texto, coleccion)
        return indices[coleccion]

    def buscar_hibrido(
        self,
        coleccion: str,
        vector: np.ndarray,
        consulta: str,
        top_k: int,
        marca: str | None = None,
        bm25: str | None = None,
        k_rrf: int | None = None,
        candidatos: int | None = None,
    ) -> list[Resultado]:
        """Búsqueda híbrida. El score es la puntuación RRF (más alto = mejor), no un coseno."""
        h = config.cargar()["hibrido"]
        bm25 = bm25 or h["bm25"]
        k_rrf = k_rrf or h["k_rrf"]
        candidatos = candidatos or h["candidatos"]
        if bm25 not in BM25_MODOS:
            raise ValueError(f"[hibrido] bm25 desconocido: {bm25!r} (opciones: {', '.join(BM25_MODOS)})")
        if bm25 != "aplicacion":
            self._comprobar_modo(bm25)
            return self.buscar_hibrido_motor(coleccion, vector, consulta, top_k, marca, k_rrf, candidatos, bm25=bm25)
        densos = self.buscar_vector(coleccion, vector, candidatos, marca=marca)
        indice = self.indice_lexico(coleccion)
        lexicos = indice.buscar(consulta, candidatos, marca)
        # El denso va primero: en un empate de RRF decide su orden.
        fusion = rrf([[r.record_id for r in densos], [i for i, _ in lexicos]], k_rrf, top_k)
        por_id = {r.record_id: r for r in densos}
        salida = []
        for pos, (rid, score) in enumerate(fusion, start=1):
            if rid in por_id:
                campos = {c: getattr(por_id[rid], c) for c in CAMPOS}
            else:
                campos = {c: indice.docs[rid].get(c) for c in CAMPOS}
            salida.append(Resultado(posicion=pos, record_id=rid, score=float(score), **campos))
        return salida

    def buscar_bm25(self, coleccion: str, consulta: str, top_k: int, marca: str | None = None, bm25: str = "aplicacion") -> list[str]:
        """Solo el ranking BM25 (product_id), para evaluarlo por separado."""
        if bm25 != "aplicacion":
            self._comprobar_modo(bm25)
            return self.buscar_bm25_motor(coleccion, consulta, top_k, marca, bm25=bm25)
        indice = self.indice_lexico(coleccion)
        return [indice.docs[i].get("product_id") for i, _ in indice.buscar(consulta, top_k, marca)]

    def _comprobar_modo(self, bm25: str) -> None:
        if bm25 not in BM25_MODOS:
            raise ValueError(f"[hibrido] bm25 desconocido: {bm25!r} (opciones: {', '.join(BM25_MODOS)})")
        if bm25 not in self.bm25_motor:
            if not self.bm25_motor:
                raise NoDisponibleEnMotor(
                    f"{self.nombre} no tiene búsqueda híbrida integrada en local: usa [hibrido] bm25 = \"aplicacion\" "
                    "(ver docs/analisis/por-motor.md)"
                )
            raise NoDisponibleEnMotor(f"{self.nombre} no tiene la búsqueda de texto {bm25!r} (tiene: {', '.join(self.modos_bm25())})")

    def buscar_hibrido_motor(self, coleccion, vector, consulta, top_k, marca, k_rrf, candidatos, bm25="motor") -> list[Resultado]:
        raise NoDisponibleEnMotor(f"{self.nombre} no tiene búsqueda híbrida integrada en local")

    def buscar_bm25_motor(self, coleccion, consulta, top_k, marca, bm25="motor") -> list[str]:
        raise NoDisponibleEnMotor(f"{self.nombre} no tiene BM25 integrado en local")


# --------------------------------------------------------------------------- Qdrant


class MotorQdrant(Motor):
    nombre = "qdrant"
    que_mide_latencia = "query_points en Qdrant con el vector ya calculado (sin el embedding de la consulta)"
    nota_escrituras = "upsert y delete se envían con wait=True: Qdrant confirma tras aplicar la operación; las lecturas se repiten hasta 10 s antes de declarar un fallo"
    bm25_motor = ("motor",)

    @property
    def descripcion_bm25(self):
        idioma = config.cargar()["hibrido"]["idioma_motor"]
        return {"motor": f"índice de texto de Qdrant con puntuación BM25 (k=1,2, b=0,75 por defecto), raíz en {idioma}"}

    def __init__(self):
        from qdrant_client import models

        self._models = models
        self.cliente = almacen.conectar()

    def crear_coleccion(self, coleccion, dimension, recrear=False):
        self._invalidar(coleccion)
        almacen.crear_coleccion(self.cliente, coleccion, dimension, recrear=recrear)

    def ingestar(self, coleccion, productos, vectores, textos=None):
        self._invalidar(coleccion)
        almacen.ingestar(self.cliente, coleccion, productos, vectores, textos)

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

    def textos(self, coleccion, ids):
        return {i: (p or {}).get(almacen.CAMPO_TEXTO) for i, p in self.leer(coleccion, ids).items()}

    def documentos(self, coleccion):
        docs, desde = [], None
        while True:
            puntos, desde = self.cliente.scroll(coleccion, limit=1000, offset=desde, with_payload=True, with_vectors=False)
            docs += [{"record_id": str(p.id), **(p.payload or {})} for p in puntos]
            if desde is None:
                return docs

    def upsert(self, coleccion, record_id, vector, payload):
        self._invalidar(coleccion)
        m = self._models
        self.cliente.upsert(coleccion, points=[m.PointStruct(id=record_id, vector=vector.tolist(), payload=payload)], wait=True)

    def borrar(self, coleccion, record_id):
        self._invalidar(coleccion)
        m = self._models
        self.cliente.delete(coleccion, points_selector=m.PointIdsList(points=[record_id]), wait=True)

    def buscar_vector(self, coleccion, vector, top_k, marca=None, exacto=False):
        return busqueda.buscar_vector(self.cliente, coleccion, vector, top_k, marca=marca, exacto=exacto)

    def _comprobar(self, coleccion):
        if not self.existe(coleccion) or self.contar(coleccion) == 0:
            raise ColeccionVacia(f"La colección {coleccion} no existe o está vacía: ejecuta antes la ingesta.")

    def borrar_coleccion(self, coleccion):
        self._invalidar(coleccion)
        if self.existe(coleccion):
            self.cliente.delete_collection(coleccion)

    def buscar_bm25_motor(self, coleccion, consulta, top_k, marca, bm25="motor"):
        """Ranking BM25 de Qdrant: índice de texto de la payload (TextQuery), con los filtros."""
        self._comprobar(coleccion)
        m = self._models
        r = self.cliente.query_points(
            coleccion, query=m.TextQuery(text=consulta), using=almacen.CAMPO_TEXTO,
            query_filter=busqueda.filtro(marca), limit=top_k, with_payload=["product_id"],
        )
        return [p.payload.get("product_id") for p in r.points]

    def buscar_hibrido_motor(self, coleccion, vector, consulta, top_k, marca, k_rrf, candidatos, bm25="motor"):
        """BM25 y fusión dentro de Qdrant, en una sola consulta: dos prefetch (texto y vector), cada
        uno con el filtro de marca y de activos, fusionados con RRF y la misma k que la aplicación."""
        self._comprobar(coleccion)
        m = self._models
        cfg = config.cargar()["qdrant"]
        f = busqueda.filtro(marca)
        r = self.cliente.query_points(
            coleccion,
            prefetch=[
                m.Prefetch(query=vector.tolist(), filter=f, limit=candidatos, params=m.SearchParams(hnsw_ef=cfg["hnsw_ef_busqueda"])),
                m.Prefetch(query=m.TextQuery(text=consulta), using=almacen.CAMPO_TEXTO, filter=f, limit=candidatos),
            ],
            query=m.RrfQuery(rrf=m.Rrf(k=k_rrf)),
            limit=top_k,
            with_payload=True,
        )
        return [
            Resultado(posicion=i + 1, record_id=str(p.id), score=float(p.score), **{c: p.payload.get(c) for c in CAMPOS})
            for i, p in enumerate(r.points)
        ]

    def limpiar(self, confirmar=False):
        return almacen.limpiar(self.cliente, confirmar=confirmar)

    def entorno(self):
        import qdrant_client

        try:
            version_servidor = self.cliente.info().version
        except Exception:
            version_servidor = None
        return {
            "motor": "qdrant",
            "qdrant_client": getattr(qdrant_client, "__version__", None),
            "qdrant_servidor": version_servidor,
            "qdrant_url": config.cargar()["qdrant"]["url"],
        }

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

    def _invalidar(self, coleccion):
        super()._invalidar(coleccion)
        self._matrices.pop(coleccion, None)

    def _col(self, coleccion):
        return self.cliente.get_collection(coleccion)

    def crear_coleccion(self, coleccion, dimension, recrear=False):
        cfg = config.cargar()
        prefijo = cfg["qdrant"]["prefijo_coleccion"] + "__"
        if not coleccion.startswith(prefijo):
            raise ValueError(f"Solo se gestionan colecciones de la actividad ({prefijo}*)")
        self._invalidar(coleccion)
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

    def ingestar(self, coleccion, productos, vectores, textos=None):
        self._invalidar(coleccion)
        lote = config.cargar()["chroma"]["lote_ingesta"]
        col = self._col(coleccion)
        filas = productos.to_dict("records")
        for i in range(0, len(filas), lote):
            trozo = filas[i : i + lote]
            col.upsert(
                ids=[f["record_id"] for f in trozo],
                embeddings=[vectores[i + j].tolist() for j in range(len(trozo))],
                metadatas=[_metadatos(datos.payload_producto(f, textos[i + j] if textos is not None else None)) for j, f in enumerate(trozo)],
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

    def textos(self, coleccion, ids):
        # leer() devuelve la forma de la payload de Qdrant, sin el texto: se lee aparte.
        r = self._col(coleccion).get(ids=ids, include=["metadatas"])
        return {i: (m or {}).get("texto") for i, m in zip(r["ids"], r["metadatas"])}

    def documentos(self, coleccion):
        col = self._col(coleccion)
        docs, pagina = [], 1000
        for desde in range(0, col.count(), pagina):
            r = col.get(include=["metadatas"], limit=pagina, offset=desde)
            docs += [{"record_id": i, **_payload(m), "texto": (m or {}).get("texto")} for i, m in zip(r["ids"], r["metadatas"])]
        return docs

    def upsert(self, coleccion, record_id, vector, payload):
        self._invalidar(coleccion)
        self._col(coleccion).upsert(ids=[record_id], embeddings=[vector.tolist()], metadatas=[_metadatos(payload)])

    def borrar(self, coleccion, record_id):
        self._invalidar(coleccion)
        self._col(coleccion).delete(ids=[record_id])

    def borrar_coleccion(self, coleccion):
        self._invalidar(coleccion)
        if self.existe(coleccion):
            self.cliente.delete_collection(coleccion)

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
            Resultado(posicion=k + 1, record_id=i, score=float(1 - d), **{c: _payload(m)[c] for c in CAMPOS})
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
            Resultado(posicion=k + 1, record_id=metas[i]["record_id"], score=float(sim[i]), **{c: metas[i][c] for c in CAMPOS})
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


# --------------------------------------------------------------------------- PostgreSQL


def _vector_sql(v) -> str:
    """Literal de pgvector ('[x,y,...]'); %.9g conserva todos los dígitos de un float32."""
    return "[" + ",".join(f"{float(x):.9g}" for x in v) + "]"


def _ident(nombre: str) -> str:
    """Nombre de tabla entre comillas dobles (las colecciones llevan '__' y minúsculas)."""
    return '"' + nombre.replace('"', '""') + '"'


_COLUMNAS = ["product_id", "title", "brand", "color", "locale", "catalog_version", "active", "texto"]
# Configuración de texto de PostgreSQL para la variante tsvector: raíz en español y sin tildes,
# como el índice de texto de Qdrant (stemmer + ascii_folding).
_CONFIG_TEXTO = "aurum_es"


class MotorPostgres(Motor):
    """PostgreSQL con pgvector (vectores, índice HNSW) y, si está instalada, pg_search (BM25 de ParadeDB).

    Una colección es una tabla con una fila por producto: los campos de la payload como columnas,
    el texto de la representación, el vector y una columna tsvector generada. La imagen local es
    la de ParadeDB, que trae pgvector y pg_search; la búsqueda densa y la híbrida con tsvector solo
    usan pgvector y PostgreSQL, que también ofrecen los servicios gestionados (por ejemplo, RDS).
    """

    nombre = "postgres"
    que_mide_latencia = "SELECT ... ORDER BY embedding <=> vector LIMIT k en PostgreSQL (pgvector, índice HNSW) con el vector ya calculado (sin el embedding de la consulta)"
    nota_escrituras = "cada upsert y delete se confirma con COMMIT antes de volver: la siguiente lectura ya lo ve; las lecturas se repiten hasta 10 s antes de declarar un fallo"

    def __init__(self):
        import psycopg

        self._psycopg = psycopg
        self._indexadas: set[str] = set()
        self.url = config.cargar()["postgres"]["url"]
        try:
            self.cliente = psycopg.connect(self.url, autocommit=True, connect_timeout=10)
        except Exception as e:
            raise almacen.MotorNoDisponible(f"PostgreSQL no responde en {_sin_clave(self.url)}. ¿Está levantado? (docker compose up -d). Detalle: {e}") from e
        self._preparar()

    # ---------------------------------------------------------------- conexión y extensiones

    def _sql(self, consulta, parametros=None) -> list[tuple]:
        with self.cliente.cursor() as cur:
            cur.execute(consulta, parametros)
            return cur.fetchall() if cur.description else []

    def _preparar(self) -> None:
        """Extensiones y configuración de texto (idempotente) y parámetros de búsqueda de la sesión."""
        cfg = config.cargar()["postgres"]
        self._sql("CREATE EXTENSION IF NOT EXISTS vector")
        self._sql("CREATE EXTENSION IF NOT EXISTS unaccent")
        disponibles = {r[0] for r in self._sql("SELECT name FROM pg_available_extensions WHERE name = 'pg_search'")}
        self.pg_search = "pg_search" in disponibles and cfg["pg_search"]
        if self.pg_search:
            self._sql("CREATE EXTENSION IF NOT EXISTS pg_search")
        if not self._sql("SELECT 1 FROM pg_ts_config WHERE cfgname = %s", (_CONFIG_TEXTO,)):
            self._sql(f"CREATE TEXT SEARCH CONFIGURATION {_CONFIG_TEXTO} (COPY = spanish)")
            self._sql(f"ALTER TEXT SEARCH CONFIGURATION {_CONFIG_TEXTO} ALTER MAPPING FOR hword, hword_part, word WITH unaccent, spanish_stem")
        self._sql(f"SET hnsw.ef_search = {int(cfg['hnsw_ef_busqueda'])}")
        modo = cfg["iterative_scan"]
        if modo not in ("off", "strict_order", "relaxed_order"):
            raise ValueError(f"[postgres] iterative_scan desconocido: {modo!r} (opciones: off, strict_order, relaxed_order)")
        self._sql(f"SET hnsw.iterative_scan = {modo}")

    @property
    def bm25_motor(self) -> tuple[str, ...]:
        return ("motor", "tsvector") if self.pg_search else ("tsvector",)

    descripcion_bm25 = {
        "motor": "pg_search (ParadeDB) con puntuación BM25 (k1=1,2, b=0,75 por defecto), raíz en español y sin tildes",
        "tsvector": "búsqueda de texto de PostgreSQL (tsvector, ts_rank; no es BM25), raíz en español y sin tildes",
    }

    # ---------------------------------------------------------------- colecciones

    def crear_coleccion(self, coleccion, dimension, recrear=False):
        prefijo = config.cargar()["qdrant"]["prefijo_coleccion"] + "__"
        if not coleccion.startswith(prefijo):
            raise ValueError(f"Solo se gestionan colecciones de la actividad ({prefijo}*)")
        self._invalidar(coleccion)
        self._indexadas.discard(coleccion)
        t = _ident(coleccion)
        if self.existe(coleccion):
            if not recrear:
                dim_actual = self._dimension(coleccion)
                if dim_actual != dimension:
                    raise ValueError(f"{coleccion} tiene dimensión {dim_actual} y el modelo produce {dimension}: hay que recrearla")
                return
            self._sql(f"DROP TABLE {t}")
        self._sql(
            f"""CREATE TABLE {t} (
                record_id text PRIMARY KEY,
                product_id text, title text, brand text, color text, locale text,
                catalog_version integer, active boolean, texto text,
                embedding vector({int(dimension)}) NOT NULL,
                tsv tsvector GENERATED ALWAYS AS (to_tsvector('{_CONFIG_TEXTO}', coalesce(texto, ''))) STORED
            )"""
        )
        # El vector se guarda dentro de la fila, no aparte (TOAST). Con 1.536 dimensiones (6 KB) y el
        # texto de «completo», PostgreSQL lo sacaba de la fila; el planificador no cuenta esa parte al
        # estimar el coste, veía la tabla pequeña y la recorría entera en lugar de usar el HNSW
        # (210 ms frente a 10 ms por búsqueda). El texto sí puede salir de la fila.
        self._sql(f"ALTER TABLE {t} ALTER COLUMN embedding SET STORAGE PLAIN")
        log.info("Tabla %s creada en PostgreSQL (dim=%d)", coleccion, dimension)

    def _dimension(self, coleccion) -> int | None:
        r = self._sql(
            "SELECT atttypmod FROM pg_attribute WHERE attrelid = %s::regclass AND attname = 'embedding'",
            (_ident(coleccion),),
        )
        return r[0][0] if r else None

    def _crear_indices(self, coleccion) -> dict[str, float]:
        """Índices de la tabla, si no existen: HNSW del vector, marca, GIN del tsvector y BM25 de pg_search.
        Se crean después de la carga inicial (más rápido que insertar en un índice ya creado).
        Devuelve los segundos de cada uno."""
        cfg = config.cargar()["postgres"]
        t = _ident(coleccion)
        base = coleccion.replace("__", "_")
        indices = {
            "hnsw": f"CREATE INDEX IF NOT EXISTS {_ident(base + '_hnsw')} ON {t} USING hnsw (embedding vector_cosine_ops) "
            f"WITH (m = {int(cfg['hnsw_m'])}, ef_construction = {int(cfg['hnsw_ef_construct'])})",
            "marca": f"CREATE INDEX IF NOT EXISTS {_ident(base + '_marca')} ON {t} (brand)",
            "tsvector": f"CREATE INDEX IF NOT EXISTS {_ident(base + '_tsv')} ON {t} USING gin (tsv)",
        }
        if self.pg_search:
            indices["bm25"] = (
                f"CREATE INDEX IF NOT EXISTS {_ident(base + '_bm25')} ON {t} USING bm25 "
                f"(record_id, (texto::pdb.simple('stemmer=spanish', 'ascii_folding=true')), (brand::pdb.literal), active)"
            )
        tiempos = {}
        for nombre, sql in indices.items():
            t0 = time.perf_counter()
            self._sql(sql)
            tiempos[nombre] = round(time.perf_counter() - t0, 2)
        return tiempos

    def ingestar(self, coleccion, productos, vectores, textos=None):
        self._invalidar(coleccion)
        lote = config.cargar()["postgres"]["lote_ingesta"]
        filas = productos.to_dict("records")
        sql = self._sql_upsert(coleccion)
        with self.cliente.transaction():
            with self.cliente.cursor() as cur:
                for i in range(0, len(filas), lote):
                    cur.executemany(
                        sql,
                        [
                            self._fila(f["record_id"], vectores[i + j], datos.payload_producto(f, textos[i + j] if textos is not None else None))
                            for j, f in enumerate(filas[i : i + lote])
                        ],
                    )
        log.info("Ingestados %d productos en %s (PostgreSQL)", len(filas), coleccion)

    def _sql_upsert(self, coleccion) -> str:
        cols = ["record_id", *_COLUMNAS, "embedding"]
        actualizar = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols[1:])
        valores = ", ".join(["%s"] * (len(cols) - 1) + ["%s::vector"])
        return f"INSERT INTO {_ident(coleccion)} ({', '.join(cols)}) VALUES ({valores}) ON CONFLICT (record_id) DO UPDATE SET {actualizar}"

    @staticmethod
    def _fila(record_id, vector, payload) -> tuple:
        # pandas marca los ausentes como NaN (float): en PostgreSQL serían el texto 'NaN', no NULL.
        return (record_id, *[_nulo(payload.get(c)) for c in _COLUMNAS], _vector_sql(vector))

    def esperar_indexacion(self, coleccion, esperados):
        """En PostgreSQL los índices se construyen con CREATE INDEX, que vuelve cuando el índice está
        completo: aquí se crean (si no existen) y se comprueba el recuento."""
        tiempos = self._crear_indices(coleccion)
        self._indexadas.add(coleccion)
        recuento = self.contar(coleccion)
        estado = {"coleccion": coleccion, "puntos": recuento, "esperados": esperados, "segundos_por_indice": tiempos,
                  "nota": "CREATE INDEX vuelve con el índice completo; con la tabla ya indexada, cada escritura actualiza los índices al confirmarse"}
        if recuento != esperados:
            raise RuntimeError(f"La tabla no tiene los productos esperados: {estado}")
        self._sql(f"ANALYZE {_ident(coleccion)}")
        log.info("Colección lista: %s", estado)
        return estado

    def existe(self, coleccion):
        return self._sql("SELECT to_regclass(%s)", (_ident(coleccion),))[0][0] is not None

    def contar(self, coleccion):
        return self._sql(f"SELECT count(*) FROM {_ident(coleccion)}")[0][0]

    def _payloads(self, coleccion, donde: str = "", parametros=None) -> list[tuple[str, dict]]:
        filas = self._sql(f"SELECT record_id, {', '.join(_COLUMNAS)} FROM {_ident(coleccion)} {donde}", parametros)
        return [(f[0], dict(zip(_COLUMNAS, f[1:]))) for f in filas]

    def leer(self, coleccion, ids):
        return dict(self._payloads(coleccion, "WHERE record_id = ANY(%s)", (list(ids),)))

    def textos(self, coleccion, ids):
        return {i: p.get("texto") for i, p in self.leer(coleccion, ids).items()}

    def documentos(self, coleccion):
        return [{"record_id": i, **p} for i, p in self._payloads(coleccion)]

    def upsert(self, coleccion, record_id, vector, payload):
        self._invalidar(coleccion)
        self._sql(self._sql_upsert(coleccion), self._fila(record_id, vector, payload))

    def borrar(self, coleccion, record_id):
        self._invalidar(coleccion)
        self._sql(f"DELETE FROM {_ident(coleccion)} WHERE record_id = %s", (record_id,))

    def borrar_coleccion(self, coleccion):
        self._invalidar(coleccion)
        self._indexadas.discard(coleccion)
        self._sql(f"DROP TABLE IF EXISTS {_ident(coleccion)}")

    # ---------------------------------------------------------------- búsqueda

    def _comprobar(self, coleccion):
        """Como en Qdrant y Chroma, cada búsqueda comprueba que la colección existe y tiene filas.
        La primera vez, además, crea los índices que falten (una tabla cargada sin esperar_indexacion)."""
        if not self.existe(coleccion) or self.contar(coleccion) == 0:
            raise ColeccionVacia(f"La colección {coleccion} no existe o está vacía: ejecuta antes la ingesta.")
        if coleccion not in self._indexadas:
            self._crear_indices(coleccion)
            self._indexadas.add(coleccion)

    @staticmethod
    def _filtro(marca, alias: str = "") -> tuple[str, list]:
        """Condición SQL de productos activos y, si se pide, de la marca (dentro de la consulta)."""
        p = f"{alias}." if alias else ""
        if marca is None:
            return f"{p}active", []
        return f"{p}active AND {p}brand = %s", [marca]

    def _resultados(self, filas) -> list[Resultado]:
        return [
            Resultado(posicion=k + 1, record_id=f[0], score=float(f[1]), **dict(zip(CAMPOS, f[2:])))
            for k, f in enumerate(filas)
        ]

    def buscar_vector(self, coleccion, vector, top_k, marca=None, exacto=False):
        self._comprobar(coleccion)
        donde, params = self._filtro(marca)
        v = _vector_sql(vector)
        sql = (
            f"SELECT record_id, 1 - (embedding <=> %s::vector) AS score, {', '.join(CAMPOS)} "
            f"FROM {_ident(coleccion)} WHERE {donde} ORDER BY embedding <=> %s::vector LIMIT %s"
        )
        if not exacto:
            return self._resultados(self._sql(sql, [v, *params, v, top_k]))
        # Oráculo sin índice: sin recorridos de índice, PostgreSQL calcula la distancia con todas las filas.
        with self.cliente.transaction():
            self._sql("SET LOCAL enable_indexscan = off")
            return self._resultados(self._sql(sql, [v, *params, v, top_k]))

    def _ranking_texto(self, coleccion, consulta, n, marca, bm25) -> tuple[str, list]:
        """Subconsulta (record_id, posición) del ranking de texto del motor, con los filtros.

        Los n mejores se eligen solo por la puntuación: así pg_search usa su recorrido Top-K (con
        record_id como desempate, no puede). Las posiciones se numeran después, con record_id como
        desempate, para que el orden de los empates no dependa de la ejecución."""
        t = _ident(coleccion)
        donde, params = self._filtro(marca)
        if bm25 == "motor":
            interior = f"SELECT record_id, pdb.score(record_id) AS s FROM {t} WHERE texto ||| %s AND {donde} ORDER BY pdb.score(record_id) DESC LIMIT %s"
            parametros = [consulta, *params, n]
        else:
            # tsvector: cualquiera de las palabras (OR), como BM25, en lugar de todas (AND).
            q = f"replace(plainto_tsquery('{_CONFIG_TEXTO}', %s)::text, '&', '|')::tsquery"
            interior = f"SELECT record_id, ts_rank(tsv, {q}) AS s FROM {t} WHERE tsv @@ {q} AND {donde} ORDER BY s DESC LIMIT %s"
            parametros = [consulta, consulta, *params, n]
        return f"SELECT record_id, ROW_NUMBER() OVER (ORDER BY s DESC, record_id) AS pos FROM ({interior}) x", parametros

    def buscar_bm25_motor(self, coleccion, consulta, top_k, marca, bm25="motor"):
        self._comprobar_modo(bm25)
        self._comprobar(coleccion)
        sub, params = self._ranking_texto(coleccion, consulta, top_k, marca, bm25)
        filas = self._sql(f"SELECT p.product_id FROM ({sub}) r JOIN {_ident(coleccion)} p USING (record_id) ORDER BY r.pos", params)
        return [f[0] for f in filas]

    def buscar_hibrido_motor(self, coleccion, vector, consulta, top_k, marca, k_rrf, candidatos, bm25="motor"):
        """Texto, vector y fusión RRF en una sola consulta SQL: dos rankings con los mismos filtros,
        1 / (k + posición) en cada uno y suma; en un empate, la mejor posición y después el denso."""
        self._comprobar_modo(bm25)
        self._comprobar(coleccion)
        t = _ident(coleccion)
        donde, pf = self._filtro(marca)
        v = _vector_sql(vector)
        texto, pt = self._ranking_texto(coleccion, consulta, candidatos, marca, bm25)
        sql = f"""
            WITH denso AS (
                SELECT record_id, ROW_NUMBER() OVER (ORDER BY dist, record_id) AS pos
                FROM (SELECT record_id, embedding <=> %s::vector AS dist FROM {t} WHERE {donde} ORDER BY embedding <=> %s::vector LIMIT %s) d
            ),
            texto AS ({texto}),
            fusion AS (
                SELECT record_id, sum(1.0 / (%s + pos)) AS score, min(pos * 2 + orden) AS desempate
                FROM (SELECT record_id, pos, 0 AS orden FROM denso UNION ALL SELECT record_id, pos, 1 FROM texto) u
                GROUP BY record_id
            )
            SELECT f.record_id, f.score, {', '.join('p.' + c for c in CAMPOS)}
            FROM fusion f JOIN {t} p USING (record_id)
            ORDER BY f.score DESC, f.desempate LIMIT %s"""
        return self._resultados(self._sql(sql, [v, *pf, v, candidatos, *pt, k_rrf, top_k]))

    # ---------------------------------------------------------------- mantenimiento e informes

    def limpiar(self, confirmar=False):
        prefijo = config.cargar()["qdrant"]["prefijo_coleccion"] + "__"
        nombres = [r[0] for r in self._sql("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND starts_with(tablename, %s)", (prefijo,))]
        if not confirmar:
            log.warning("Limpieza no confirmada: se borrarían de PostgreSQL %s", nombres)
            return []
        for n in nombres:
            self.borrar_coleccion(n)
        return nombres

    def entorno(self):
        import importlib.metadata as md

        ext = dict(self._sql("SELECT extname, extversion FROM pg_extension"))
        return {
            "motor": "postgres",
            "psycopg": md.version("psycopg"),
            "postgres_servidor": self._sql("SHOW server_version")[0][0],
            "pgvector": ext.get("vector"),
            "pg_search": ext.get("pg_search"),
            "postgres_url": _sin_clave(self.url),
        }

    def parametros_indice(self):
        c = config.cargar()["postgres"]
        return {
            "tipo": "HNSW (pgvector)", "distancia": "cosine",
            **{k: c[k] for k in ["hnsw_m", "hnsw_ef_construct", "hnsw_ef_busqueda", "iterative_scan"]},
        }


def _nulo(valor):
    """None en lugar de NaN (así marca pandas una celda ausente)."""
    return None if isinstance(valor, float) and valor != valor else valor


def _sin_clave(url: str) -> str:
    """La URL sin la contraseña, para los mensajes y los ficheros de resultados."""
    u = urlparse(url)
    if u.password is None:
        return url
    return url.replace(f":{u.password}@", ":***@", 1)


def crear(nombre: str | None = None) -> Motor:
    nombre = nombre or config.cargar()["motor"]["por_defecto"]
    if nombre == "qdrant":
        return MotorQdrant()
    if nombre == "chroma":
        return MotorChroma()
    if nombre == "postgres":
        return MotorPostgres()
    if nombre == "opensearch":
        from aurum.motor_opensearch import MotorOpenSearch

        return MotorOpenSearch()
    raise ValueError(f"Motor desconocido: {nombre!r} (opciones: {', '.join(MOTORES)})")
