"""Motor de OpenSearch (entrega 12): k-NN con HNSW (motor faiss), BM25 propio y fusión RRF.

Una colección es un índice de un solo fragmento y sin réplicas (un único nodo en Docker). Los
identificadores de los documentos son los record_id del catálogo. La búsqueda densa usa el filtro
«eficiente» de k-NN, que va dentro de la consulta; la híbrida integrada es una consulta «hybrid»
con las dos partes y una tubería de búsqueda que las fusiona con RRF.
"""

from __future__ import annotations

import logging
import time

import numpy as np
import pandas as pd

from aurum import almacen, config, datos
from aurum.busqueda import ColeccionVacia, Resultado
from aurum.motores import CAMPOS, Motor, _nulo

log = logging.getLogger(__name__)

# Campos de la payload que se guardan en cada documento, además del vector.
_CAMPOS_PAYLOAD = ["product_id", "title", "brand", "color", "locale", "catalog_version", "active", "texto"]
# Analizador del texto: raíz en español y sin tildes, como en Qdrant y PostgreSQL.
_ANALIZADOR = "aurum_es"
_SIN_VECTOR = {"excludes": ["embedding"]}


def _mapeo(dimension: int, cfg: dict) -> dict:
    """Ajustes y campos del índice. Solo se indexan los campos por los que se busca o se filtra."""
    solo_guardado = {"type": "keyword", "index": False, "doc_values": False}
    return {
        "settings": {
            "index": {
                "knn": True,
                "number_of_shards": 1,
                "number_of_replicas": 0,
                # El grafo HNSW se construye siempre, también en segmentos pequeños.
                "knn.advanced.approximate_threshold": 0,
            },
            "analysis": {
                "filter": {"raiz_es": {"type": "stemmer", "language": "spanish"}},
                "analyzer": {_ANALIZADOR: {"type": "custom", "tokenizer": "standard", "filter": ["lowercase", "raiz_es", "asciifolding"]}},
            },
        },
        "mappings": {
            "dynamic": "strict",
            "properties": {
                "product_id": {"type": "keyword"},
                "title": solo_guardado,
                "brand": {"type": "keyword"},
                "color": solo_guardado,
                "locale": solo_guardado,
                "catalog_version": {"type": "integer"},
                "active": {"type": "boolean"},
                "texto": {"type": "text", "analyzer": _ANALIZADOR},
                "embedding": {
                    "type": "knn_vector",
                    "dimension": int(dimension),
                    "method": {
                        "name": "hnsw",
                        "engine": "faiss",
                        "space_type": "cosinesimil",
                        "parameters": {"m": int(cfg["hnsw_m"]), "ef_construction": int(cfg["hnsw_ef_construct"])},
                    },
                },
            },
        },
    }


def _filtros(marca: str | None) -> list[dict]:
    """Condiciones de productos activos y, si se pide, de la marca (dentro de la consulta)."""
    filtros = [{"term": {"active": True}}]
    if marca is not None:
        filtros.append({"term": {"brand": marca}})
    return filtros


def _documento(payload: dict, vector) -> dict:
    return {**{c: _nulo(payload.get(c)) for c in _CAMPOS_PAYLOAD}, "embedding": [float(x) for x in vector]}


class MotorOpenSearch(Motor):
    nombre = "opensearch"
    que_mide_latencia = "consulta knn en OpenSearch (servidor en Docker, por HTTP) con el vector ya calculado (sin el embedding de la consulta)"
    nota_escrituras = "upsert y delete se envían con refresh=true: la operación vuelve cuando ya es visible en las búsquedas; las lecturas se repiten hasta 10 s antes de declarar un fallo"
    bm25_motor = ("motor",)
    descripcion_bm25 = {"motor": "BM25 de OpenSearch (k1=1,2, b=0,75 por defecto), raíz en español y sin tildes"}

    def __init__(self):
        from opensearchpy import OpenSearch

        self.url = config.cargar()["opensearch"]["url"]
        try:
            self.cliente = OpenSearch(hosts=[self.url], timeout=120)
            self.version = self.cliente.info()["version"]["number"]
        except Exception as e:  # el cliente lanza distintos errores de red
            raise almacen.MotorNoDisponible(f"OpenSearch no responde en {self.url}. ¿Está levantado? (docker compose up -d). Detalle: {e}") from e
        self._tuberias: set[int] = set()

    # ---------------------------------------------------------------- colecciones

    def _comprobar_prefijo(self, coleccion):
        prefijo = config.cargar()["qdrant"]["prefijo_coleccion"] + "__"
        if not coleccion.startswith(prefijo):
            raise ValueError(f"Solo se gestionan colecciones de la actividad ({prefijo}*)")

    def crear_coleccion(self, coleccion, dimension, recrear=False):
        self._comprobar_prefijo(coleccion)
        self._invalidar(coleccion)
        if self.existe(coleccion):
            if not recrear:
                actual = self._dimension(coleccion)
                if actual != dimension:
                    raise ValueError(f"{coleccion} tiene dimensión {actual} y el modelo produce {dimension}: hay que recrearla")
                return
            self.cliente.indices.delete(index=coleccion)
        self.cliente.indices.create(index=coleccion, body=_mapeo(dimension, config.cargar()["opensearch"]))
        log.info("Índice %s creado en OpenSearch (dim=%d)", coleccion, dimension)

    def _dimension(self, coleccion) -> int:
        mapeo = self.cliente.indices.get_mapping(index=coleccion)
        return mapeo[coleccion]["mappings"]["properties"]["embedding"]["dimension"]

    def ingestar(self, coleccion, productos: pd.DataFrame, vectores: np.ndarray, textos=None):
        from opensearchpy import helpers

        self._invalidar(coleccion)
        lote = config.cargar()["opensearch"]["lote_ingesta"]
        filas = productos.to_dict("records")
        acciones = (
            {
                "_op_type": "index",
                "_index": coleccion,
                "_id": f["record_id"],
                **_documento(datos.payload_producto(f, textos[i] if textos is not None else None), vectores[i]),
            }
            for i, f in enumerate(filas)
        )
        helpers.bulk(self.cliente, acciones, chunk_size=lote, request_timeout=300)
        self.cliente.indices.refresh(index=coleccion)
        log.info("Ingestados %d productos en %s (OpenSearch)", len(filas), coleccion)

    def esperar_indexacion(self, coleccion, esperados):
        """Une los segmentos en uno (lo recomendado para un índice k-NN recién cargado) y comprueba
        que el índice está disponible y con el recuento esperado."""
        limite = config.cargar()["opensearch"]["espera_indexacion_s"]
        t0 = time.perf_counter()
        self.cliente.indices.forcemerge(index=coleccion, max_num_segments=1, request_timeout=limite)
        self.cliente.indices.refresh(index=coleccion)
        salud = self.cliente.cluster.health(index=coleccion, wait_for_status="green", timeout=f"{limite}s", request_timeout=limite + 10)
        recuento = self.contar(coleccion)
        estado = {
            "coleccion": coleccion,
            "puntos": recuento,
            "esperados": esperados,
            "estado": salud["status"],
            "segundos_union_segmentos": round(time.perf_counter() - t0, 2),
        }
        if salud["status"] != "green" or recuento != esperados:
            raise TimeoutError(f"La colección no quedó lista a tiempo: {estado}")
        log.info("Colección lista: %s", estado)
        return estado

    def existe(self, coleccion):
        return bool(self.cliente.indices.exists(index=coleccion))

    def contar(self, coleccion):
        return self.cliente.count(index=coleccion)["count"]

    def leer(self, coleccion, ids):
        if not ids:
            return {}
        r = self.cliente.mget(index=coleccion, body={"ids": list(ids)}, _source_excludes="embedding")
        return {d["_id"]: {c: d["_source"].get(c) for c in _CAMPOS_PAYLOAD} for d in r["docs"] if d.get("found")}

    def textos(self, coleccion, ids):
        return {i: p.get("texto") for i, p in self.leer(coleccion, ids).items()}

    def documentos(self, coleccion):
        from opensearchpy import helpers

        todos = helpers.scan(self.cliente, index=coleccion, query={"query": {"match_all": {}}, "_source": _SIN_VECTOR}, size=1000)
        return [{"record_id": d["_id"], **{c: d["_source"].get(c) for c in _CAMPOS_PAYLOAD}} for d in todos]

    def upsert(self, coleccion, record_id, vector, payload):
        self._invalidar(coleccion)
        self.cliente.index(index=coleccion, id=record_id, body=_documento(payload, vector), refresh="true")

    def borrar(self, coleccion, record_id):
        self._invalidar(coleccion)
        self.cliente.delete(index=coleccion, id=record_id, refresh="true", ignore=404)

    def borrar_coleccion(self, coleccion):
        self._invalidar(coleccion)
        if self.existe(coleccion):
            self.cliente.indices.delete(index=coleccion)

    # ---------------------------------------------------------------- búsqueda

    def _comprobar(self, coleccion):
        if not self.existe(coleccion) or self.contar(coleccion) == 0:
            raise ColeccionVacia(f"La colección {coleccion} no existe o está vacía: ejecuta antes la ingesta.")

    def _knn(self, vector, k: int, marca: str | None) -> dict:
        ef = config.cargar()["opensearch"]["hnsw_ef_busqueda"]
        return {
            "knn": {
                "embedding": {
                    "vector": [float(x) for x in vector],
                    "k": k,
                    "filter": {"bool": {"filter": _filtros(marca)}},
                    "method_parameters": {"ef_search": ef},
                }
            }
        }

    @staticmethod
    def _texto(consulta: str, marca: str | None) -> dict:
        return {"bool": {"must": {"match": {"texto": {"query": consulta}}}, "filter": _filtros(marca)}}

    def _buscar(self, coleccion, cuerpo, **parametros) -> list[dict]:
        return self.cliente.search(index=coleccion, body={**cuerpo, "_source": _SIN_VECTOR}, params=parametros)["hits"]["hits"]

    @staticmethod
    def _resultados(aciertos, puntuacion) -> list[Resultado]:
        return [
            Resultado(posicion=k + 1, record_id=a["_id"], score=float(puntuacion(a["_score"])), **{c: a["_source"].get(c) for c in CAMPOS})
            for k, a in enumerate(aciertos)
        ]

    def buscar_vector(self, coleccion, vector, top_k, marca=None, exacto=False):
        self._comprobar(coleccion)
        if not exacto:
            # faiss con coseno puntúa (1 + similitud) / 2: se deshace para dar la similitud, como Qdrant.
            aciertos = self._buscar(coleccion, {"size": top_k, "query": self._knn(vector, top_k, marca)})
            return self._resultados(aciertos, lambda s: 2 * s - 1)
        # Oráculo sin índice: script_score calcula la similitud con todos los documentos del filtro.
        consulta = {
            "script_score": {
                "query": {"bool": {"filter": _filtros(marca)}},
                "script": {
                    "source": "knn_score",
                    "lang": "knn",
                    "params": {"field": "embedding", "query_value": [float(x) for x in vector], "space_type": "cosinesimil"},
                },
            }
        }
        # El script puntúa en la misma escala que la búsqueda k-NN: (1 + similitud) / 2.
        return self._resultados(self._buscar(coleccion, {"size": top_k, "query": consulta}), lambda s: 2 * s - 1)

    def buscar_bm25_motor(self, coleccion, consulta, top_k, marca, bm25="motor"):
        self._comprobar_modo(bm25)
        self._comprobar(coleccion)
        aciertos = self._buscar(coleccion, {"size": top_k, "query": self._texto(consulta, marca)})
        return [a["_source"].get("product_id") for a in aciertos]

    def _tuberia(self, k_rrf: int) -> str:
        """Tubería de búsqueda que fusiona las partes de una consulta «hybrid» con RRF y la k dada."""
        nombre = f"aurum-rrf-{int(k_rrf)}"
        if k_rrf not in self._tuberias:
            cuerpo = {"phase_results_processors": [{"score-ranker-processor": {"combination": {"technique": "rrf", "rank_constant": int(k_rrf)}}}]}
            self.cliente.transport.perform_request("PUT", f"/_search/pipeline/{nombre}", body=cuerpo)
            self._tuberias.add(k_rrf)
        return nombre

    def buscar_hibrido_motor(self, coleccion, vector, consulta, top_k, marca, k_rrf, candidatos, bm25="motor"):
        """BM25 y vector en una sola consulta «hybrid», cada parte con los mismos filtros. Cada parte
        aporta sus `candidatos` mejores (size), y de la fusión se toman los `top_k` primeros."""
        self._comprobar_modo(bm25)
        self._comprobar(coleccion)
        n = max(candidatos, top_k)
        cuerpo = {"size": n, "query": {"hybrid": {"queries": [self._knn(vector, n, marca), self._texto(consulta, marca)]}}}
        aciertos = self._buscar(coleccion, cuerpo, search_pipeline=self._tuberia(k_rrf))
        return self._resultados(aciertos[:top_k], lambda s: s)

    # ---------------------------------------------------------------- mantenimiento e informes

    def limpiar(self, confirmar=False):
        prefijo = config.cargar()["qdrant"]["prefijo_coleccion"] + "__"
        nombres = sorted(self.cliente.indices.get(index=prefijo + "*"))
        if not confirmar:
            log.warning("Limpieza no confirmada: se borrarían de OpenSearch %s", nombres)
            return []
        for n in nombres:
            self.borrar_coleccion(n)
        return nombres

    def entorno(self):
        import importlib.metadata as md

        return {
            "motor": "opensearch",
            "opensearch_py": md.version("opensearch-py"),
            "opensearch_servidor": self.version,
            "opensearch_url": self.url,
        }

    def parametros_indice(self):
        c = config.cargar()["opensearch"]
        return {"tipo": "HNSW (faiss)", "distancia": "cosinesimil", **{k: c[k] for k in ["hnsw_m", "hnsw_ef_construct", "hnsw_ef_busqueda"]}}
