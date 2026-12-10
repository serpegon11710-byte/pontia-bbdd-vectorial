"""Pruebas de la caché de embeddings, el cálculo por lotes y las métricas."""

import numpy as np
import pytest

from aurum import metricas


def test_lotes_y_normalizacion(embedder):
    v = embedder.codificar([f"texto {i}" for i in range(10)])
    assert embedder.lotes == [4, 4, 2]  # lote = 4
    assert v.shape == (10, 16)
    assert np.allclose(np.linalg.norm(v, axis=1), 1.0)


def test_cache_no_recalcula(embedder):
    a = embedder.codificar(["uno", "dos"])
    b = embedder.codificar(["dos", "uno"])
    assert embedder.textos_calculados == 2
    assert np.allclose(a[0], b[1]) and np.allclose(a[1], b[0])


def test_cache_distingue_consulta_y_documento(embedder):
    embedder.codificar(["igual"], "documento")
    embedder.codificar(["igual"], "consulta")
    assert embedder.textos_calculados == 2


def test_texto_vacio_rechazado(embedder):
    with pytest.raises(ValueError):
        embedder.codificar(["bien", "  "])


def test_metricas():
    rel = {"a": 3, "b": 2, "c": 1, "d": 0}
    assert metricas.ndcg_at_k(["a", "b", "c", "d"], rel) == pytest.approx(1.0)
    assert metricas.ndcg_at_k(["x", "y"], rel) == 0.0
    assert metricas.recall_at_k(["a", "c"], rel) == 0.5  # relevantes: a y b (E y S)
    assert metricas.mrr_at_k(["c", "x", "b"], rel) == pytest.approx(1 / 3)
    assert metricas.juzgados_en_top(["a", "x"], rel, k=2) == 0.5
