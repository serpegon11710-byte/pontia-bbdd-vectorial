"""Cálculo de embeddings con caché persistente.

La caché (SQLite en cache/embeddings/) guarda cada vector con una clave que combina el
modelo, el tipo de texto (documento o consulta) y el propio texto. Si cambia el modelo o
la forma de construir el texto, la clave cambia y se calcula un vector nuevo: nunca se
reutiliza un vector que no corresponde. Repetir una ingesta no vuelve a llamar a la API.
"""

from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
import time
from pathlib import Path

import numpy as np

from aurum import config

log = logging.getLogger(__name__)


class ProveedorNoDisponible(RuntimeError):
    """El proveedor de embeddings no responde o no está configurado."""


class CacheEmbeddings:
    def __init__(self, ruta: Path):
        ruta.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(ruta)
        self.con.execute("CREATE TABLE IF NOT EXISTS emb (clave TEXT PRIMARY KEY, modelo TEXT, dim INTEGER, vector BLOB)")

    @staticmethod
    def clave(modelo: str, tipo: str, texto: str) -> str:
        return hashlib.sha256(f"{modelo}\x1f{tipo}\x1f{texto}".encode("utf-8")).hexdigest()

    def obtener(self, claves: list[str]) -> dict[str, np.ndarray]:
        res: dict[str, np.ndarray] = {}
        for i in range(0, len(claves), 900):
            trozo = claves[i : i + 900]
            filas = self.con.execute(
                f"SELECT clave, vector FROM emb WHERE clave IN ({','.join('?' * len(trozo))})", trozo
            ).fetchall()
            res.update({c: np.frombuffer(v, dtype=np.float32) for c, v in filas})
        return res

    def guardar(self, modelo: str, pares: list[tuple[str, np.ndarray]]) -> None:
        self.con.executemany(
            "INSERT OR REPLACE INTO emb VALUES (?, ?, ?, ?)",
            [(c, modelo, len(v), np.asarray(v, dtype=np.float32).tobytes()) for c, v in pares],
        )
        self.con.commit()


class Embedder:
    """Interfaz común de los proveedores. `tipo` es "documento" o "consulta"."""

    proveedor: str
    modelo: str
    dimension: int

    def __init__(self, cache: CacheEmbeddings, lote: int):
        self.cache = cache
        self.lote = lote
        self.llamadas_api = 0
        self.textos_calculados = 0

    def _calcular(self, textos: list[str], tipo: str) -> np.ndarray:
        raise NotImplementedError

    def codificar(self, textos: list[str], tipo: str = "documento") -> np.ndarray:
        """Vectores normalizados (norma 1) en el orden de `textos`, usando la caché."""
        if any(not t or not t.strip() for t in textos):
            raise ValueError("No se puede codificar un texto vacío: revisa la representación del producto o la consulta")
        claves = [CacheEmbeddings.clave(self.modelo, tipo, t) for t in textos]
        en_cache = self.cache.obtener(list(dict.fromkeys(claves)))
        pendientes = list(dict.fromkeys(t for t, c in zip(textos, claves) if c not in en_cache))
        if pendientes:
            log.info("%s: %d textos en caché, %d por calcular", self.modelo, len(textos) - len(pendientes), len(pendientes))
        for i in range(0, len(pendientes), self.lote):
            trozo = pendientes[i : i + self.lote]
            vectores = self._calcular(trozo, tipo)
            vectores = vectores / np.linalg.norm(vectores, axis=1, keepdims=True)
            pares = [(CacheEmbeddings.clave(self.modelo, tipo, t), v) for t, v in zip(trozo, vectores)]
            self.cache.guardar(self.modelo, pares)
            en_cache.update(pares)
            self.textos_calculados += len(trozo)
            log.info("%s: %d/%d calculados", self.modelo, min(i + self.lote, len(pendientes)), len(pendientes))
        return np.vstack([en_cache[c] for c in claves]).astype(np.float32)


class EmbedderOpenAI(Embedder):
    proveedor = "openai"

    def __init__(self, cache: CacheEmbeddings, lote: int, modelo: str):
        super().__init__(cache, lote)
        self.modelo = modelo
        self.dimension = {"text-embedding-3-small": 1536, "text-embedding-3-large": 3072}.get(modelo, 1536)
        self._cliente = None

    def _cliente_openai(self):
        if self._cliente is None:
            if not os.environ.get("OPENAI_API_KEY"):
                raise ProveedorNoDisponible("Falta OPENAI_API_KEY en .env (ver .env_template).")
            from openai import OpenAI

            self._cliente = OpenAI(max_retries=5, timeout=60)
        return self._cliente

    def _calcular(self, textos: list[str], tipo: str) -> np.ndarray:
        from openai import APIConnectionError, AuthenticationError, RateLimitError

        try:
            resp = self._cliente_openai().embeddings.create(model=self.modelo, input=textos)
        except AuthenticationError as e:
            raise ProveedorNoDisponible(f"OpenAI rechaza la clave: {e}") from e
        except (APIConnectionError, RateLimitError) as e:
            raise ProveedorNoDisponible(f"OpenAI no disponible: {e}") from e
        self.llamadas_api += 1
        return np.array([d.embedding for d in resp.data], dtype=np.float32)


class EmbedderLocal(Embedder):
    """Modelo de sentence-transformers en CPU. e5 requiere los prefijos query:/passage:."""

    proveedor = "local"

    def __init__(self, cache: CacheEmbeddings, lote: int, modelo: str):
        super().__init__(cache, lote)
        self.modelo = modelo
        from sentence_transformers import SentenceTransformer

        self._st = SentenceTransformer(modelo, device="cpu")
        self.dimension = self._st.get_embedding_dimension()
        self._prefijos = {"consulta": "query: ", "documento": "passage: "} if "e5" in modelo else {}

    def _calcular(self, textos: list[str], tipo: str) -> np.ndarray:
        prefijo = self._prefijos.get(tipo, "")
        inicio = time.perf_counter()
        v = self._st.encode([prefijo + t for t in textos], batch_size=32, normalize_embeddings=True)
        log.debug("Lote local de %d textos en %.1f s", len(textos), time.perf_counter() - inicio)
        return np.asarray(v, dtype=np.float32)


def crear(proveedor: str | None = None) -> Embedder:
    cfg = config.cargar()["embeddings"]
    proveedor = proveedor or cfg["proveedor"]
    cache = CacheEmbeddings(config.ruta(cfg["cache"]))
    if proveedor == "openai":
        return EmbedderOpenAI(cache, cfg["lote"], cfg["modelo_openai"])
    if proveedor == "local":
        return EmbedderLocal(cache, cfg["lote"], cfg["modelo_local"])
    raise ValueError(f"Proveedor desconocido: {proveedor!r}")
