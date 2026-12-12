"""Búsqueda híbrida: fusión de rankings léxico (BM25) y denso (vectores) por Reciprocal Rank Fusion.

RRF (Cormack, Clarke y Büttcher, 2009) suma, para cada producto, 1 / (k + posición) en cada
ranking en el que aparece. Solo usa posiciones, no puntuaciones: no hace falta normalizar el
score de BM25 (sin límite superior) con el coseno del vector (entre -1 y 1). La constante k
atenúa el peso de las primeras posiciones; 60 es el valor del artículo original.

Desde la entrega 8 hay dos formas de hacerla (`[hibrido] bm25` en config.toml):

- "aplicacion": el BM25 y la fusión los calcula la aplicación (`IndiceLexico` y `rrf`) sobre el
  estado actual de la colección, con los mismos filtros que la búsqueda densa. Sirve para Qdrant
  y para Chroma, que en local no tiene índice disperso ni búsqueda híbrida.
- "motor": el motor hace el BM25 y la fusión en una sola consulta. Qdrant, con el índice de
  texto de la payload (MotorQdrant.buscar_hibrido_motor); PostgreSQL, con pg_search (entrega 11).
- "tsvector" (entrega 11, solo PostgreSQL): la búsqueda de texto propia de PostgreSQL (tsvector y
  ts_rank, que no es BM25) y la fusión en SQL. No necesita extensiones fuera de las habituales.
"""

from __future__ import annotations

from aurum import lexico

BM25_MODOS = ("aplicacion", "motor", "tsvector")


def rrf(rankings: list[list[str]], k: int = 60, top_k: int = 10) -> list[tuple[str, float]]:
    """Fusiona rankings de identificadores (el mejor primero) y devuelve los top_k con su puntuación RRF.

    Un identificador repetido dentro del mismo ranking cuenta solo en su mejor posición.
    Los empates se resuelven por la mejor posición alcanzada en cualquier ranking y, después,
    por el orden de los rankings (el primero manda), para que el resultado sea determinista.
    """
    if k <= 0:
        raise ValueError("k debe ser positivo")
    puntos: dict[str, float] = {}
    mejor: dict[str, tuple[int, int]] = {}
    for r, ranking in enumerate(rankings):
        vistos: set[str] = set()
        for pos, ident in enumerate(ranking, start=1):
            if ident in vistos:
                continue
            vistos.add(ident)
            puntos[ident] = puntos.get(ident, 0.0) + 1.0 / (k + pos)
            mejor[ident] = min(mejor.get(ident, (pos, r)), (pos, r))
    orden = sorted(puntos, key=lambda i: (-puntos[i], mejor[i]))
    return [(i, puntos[i]) for i in orden[:top_k]]


class IndiceLexico:
    """BM25 de la aplicación sobre los documentos que hay ahora en la colección.

    Se construye con lo que devuelve `Motor.documentos()` (record_id, texto, marca, activo y el
    resto de la payload), así que ve los eventos ya aplicados: las bajas no están y las altas sí.
    El filtro de marca y el de productos activos se aplican antes de elegir los candidatos, como
    el filtro dentro de la búsqueda del motor.
    """

    def __init__(self, documentos: list[dict]):
        self.docs = {d["record_id"]: d for d in documentos}
        ids = list(self.docs)
        self.bm25 = lexico.BM25(ids, [self.docs[i].get("texto") or "" for i in ids])
        self.sin_texto = sum(1 for d in documentos if not d.get("texto"))

    def __len__(self) -> int:
        return len(self.docs)

    def buscar(self, consulta: str, n: int, marca: str | None = None) -> list[tuple[str, float]]:
        permitidos = {i for i, d in self.docs.items() if d.get("active") is True and (marca is None or d.get("brand") == marca)}
        return self.bm25.buscar(consulta, n, permitidos)
