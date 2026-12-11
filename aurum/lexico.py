"""Baseline léxico: BM25 sobre el mismo texto que se codifica.

Implementación propia (Okapi BM25, k1=1.5, b=0.75) para que el baseline sea interpretable:
solo puntúa coincidencias de palabras, sin ninguna noción de significado.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

_PALABRA = re.compile(r"[a-z0-9]+")


def tokenizar(texto: str) -> list[str]:
    """Minúsculas, sin tildes, solo alfanuméricos."""
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return _PALABRA.findall(texto)


class BM25:
    def __init__(self, ids: list[str], textos: list[str], k1: float = 1.5, b: float = 0.75):
        self.ids = ids
        self.k1, self.b = k1, b
        self.docs = [Counter(tokenizar(t)) for t in textos]
        self.largos = [sum(d.values()) for d in self.docs]
        self.largo_medio = sum(self.largos) / max(len(self.largos), 1)
        df = Counter(tok for d in self.docs for tok in d)
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        # Índice invertido: para cada palabra, los documentos que la contienen y su frecuencia.
        # Una consulta solo recorre los documentos de sus palabras, no todo el catálogo.
        self.postings: dict[str, list[tuple[int, int]]] = {}
        for i, d in enumerate(self.docs):
            for t, tf in d.items():
                self.postings.setdefault(t, []).append((i, tf))

    def buscar(self, consulta: str, top_k: int = 10, permitidos: set[str] | None = None) -> list[tuple[str, float]]:
        """Los top_k documentos con puntuación positiva. Con `permitidos`, solo esos identificadores
        (el filtro se aplica antes de elegir los top_k, como el filtro dentro de la búsqueda del motor).
        Un término repetido en la consulta cuenta tantas veces como aparece."""
        puntos: dict[int, float] = {}
        for t in tokenizar(consulta):
            if t not in self.idf:
                continue
            for i, tf in self.postings[t]:
                norm = tf + self.k1 * (1 - self.b + self.b * self.largos[i] / self.largo_medio)
                puntos[i] = puntos.get(i, 0.0) + self.idf[t] * tf * (self.k1 + 1) / norm
        res = [(i, s) for i, s in puntos.items() if s > 0 and (permitidos is None or self.ids[i] in permitidos)]
        # Por puntuación y, en empate, por posición en el índice: el mismo orden que el recorrido completo.
        res.sort(key=lambda x: (-x[1], x[0]))
        return [(self.ids[i], s) for i, s in res[:top_k]]
