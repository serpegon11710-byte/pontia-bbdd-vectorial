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

    def buscar(self, consulta: str, top_k: int = 10) -> list[tuple[str, float]]:
        terminos = [t for t in tokenizar(consulta) if t in self.idf]
        puntuaciones = []
        for i, d in enumerate(self.docs):
            s = 0.0
            for t in terminos:
                tf = d.get(t, 0)
                if tf:
                    s += self.idf[t] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self.largos[i] / self.largo_medio))
            if s > 0:
                puntuaciones.append((self.ids[i], s))
        puntuaciones.sort(key=lambda x: -x[1])
        return puntuaciones[:top_k]
