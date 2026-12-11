"""Búsqueda híbrida: fusión de rankings léxico (BM25) y denso (vectores) por Reciprocal Rank Fusion.

RRF (Cormack, Clarke y Büttcher, 2009) suma, para cada producto, 1 / (k + posición) en cada
ranking en el que aparece. Solo usa posiciones, no puntuaciones: no hace falta normalizar el
score de BM25 (sin límite superior) con el coseno del vector (entre -1 y 1). La constante k
atenúa el peso de las primeras posiciones; 60 es el valor del artículo original.
"""

from __future__ import annotations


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
