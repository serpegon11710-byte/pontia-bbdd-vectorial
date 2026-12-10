"""Métricas de ranking sobre las consultas de desarrollo.

Relevancia graduada ESCI para nDCG: E=3, S=2, C=1, I=0.
Para Recall@10 y MRR@10 se consideran **relevantes las etiquetas E y S** (relevancia >= 2):
un sustituto satisface la necesidad del usuario; un complemento no. Esta elección es fija
para todos los experimentos.
Los productos recuperados sin juicio cuentan como relevancia 0 (no se puede saber si lo son).
"""

from __future__ import annotations

import math

UMBRAL_RELEVANTE = 2


def ndcg_at_k(recuperados: list[str], relevancias: dict[str, int], k: int = 10) -> float:
    dcg = sum(relevancias.get(p, 0) / math.log2(i + 2) for i, p in enumerate(recuperados[:k]))
    ideal = sorted(relevancias.values(), reverse=True)[:k]
    idcg = sum(r / math.log2(i + 2) for i, r in enumerate(ideal))
    return dcg / idcg if idcg > 0 else 0.0


def recall_at_k(recuperados: list[str], relevancias: dict[str, int], k: int = 10) -> float:
    relevantes = {p for p, r in relevancias.items() if r >= UMBRAL_RELEVANTE}
    if not relevantes:
        return 0.0
    return len(relevantes & set(recuperados[:k])) / len(relevantes)


def mrr_at_k(recuperados: list[str], relevancias: dict[str, int], k: int = 10) -> float:
    for i, p in enumerate(recuperados[:k]):
        if relevancias.get(p, 0) >= UMBRAL_RELEVANTE:
            return 1.0 / (i + 1)
    return 0.0


def juzgados_en_top(recuperados: list[str], relevancias: dict[str, int], k: int = 10) -> float:
    """Fracción del top-k que tiene juicio: si es baja, las métricas infravaloran el sistema."""
    return sum(p in relevancias for p in recuperados[:k]) / k


def percentil(valores: list[float], p: float) -> float:
    orden = sorted(valores)
    if not orden:
        return 0.0
    pos = (len(orden) - 1) * p / 100
    bajo, alto = math.floor(pos), math.ceil(pos)
    return orden[bajo] + (orden[alto] - orden[bajo]) * (pos - bajo)
