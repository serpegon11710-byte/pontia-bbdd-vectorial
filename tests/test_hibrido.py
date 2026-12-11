"""Pruebas de la fusión RRF de la búsqueda híbrida (sin motor ni embeddings)."""

import pytest

from aurum.hibrido import rrf


def test_rrf_suma_posiciones():
    # "b" es 2.º en los dos rankings: 2/(60+2) > 1/(60+1) de "a" o "c".
    res = rrf([["a", "b"], ["c", "b"]], k=60)
    assert [i for i, _ in res] == ["b", "a", "c"]
    assert res[0][1] == pytest.approx(2 / 62)


def test_rrf_un_solo_ranking_conserva_el_orden():
    assert [i for i, _ in rrf([["x", "y", "z"]])] == ["x", "y", "z"]


def test_rrf_empate_lo_decide_el_primer_ranking():
    # "a" y "c" suman lo mismo (1.º en un ranking); gana el del primer ranking.
    assert [i for i, _ in rrf([["a"], ["c"]])] == ["a", "c"]


def test_rrf_repetido_cuenta_una_vez_y_top_k():
    # "a" suma solo 1/61; "b" (3.º y 1.º) suma 1/63 + 1/61.
    res = rrf([["a", "a", "b"], ["b"]], top_k=1)
    assert res == [("b", pytest.approx(1 / 63 + 1 / 61))]


def test_rrf_k_no_valido():
    with pytest.raises(ValueError):
        rrf([["a"]], k=0)
