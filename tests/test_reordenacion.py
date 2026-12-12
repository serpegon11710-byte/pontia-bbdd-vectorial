"""Pruebas de la reordenación con cross-encoder, con un modelo y un motor falsos (sin descargas)."""

import json

import pytest

from aurum import reordenacion
from aurum.busqueda import Resultado


class CrossEncoderFalso:
    """Puntúa cada par por el número de palabras de la consulta que aparecen en el texto."""

    def predict(self, pares, batch_size=32, show_progress_bar=False):
        return [float(sum(p in t.lower().split() for p in c.lower().split())) for c, t in pares]


class MotorFalso:
    def __init__(self, textos):
        self._textos = textos
        self.llamadas = []

    def textos(self, coleccion, ids):
        return {i: self._textos[i] for i in ids if i in self._textos}

    def buscar_vector(self, coleccion, vector, top_k, marca=None):
        self.llamadas.append(("densa", top_k, marca))
        return []

    def buscar_hibrido(self, coleccion, vector, consulta, top_k, marca=None, bm25=None):
        self.llamadas.append(("hibrida", top_k, marca, bm25))
        return []


def _res(i: int, titulo: str) -> Resultado:
    return Resultado(posicion=i, product_id=f"P{i}", record_id=f"r{i}", title=titulo, brand=None, color=None, catalog_version=1, score=0.5)


@pytest.fixture(autouse=True)
def modelo_falso(monkeypatch):
    monkeypatch.setattr(reordenacion, "cargar", lambda modelo: CrossEncoderFalso())


def test_reordena_por_la_puntuacion_y_recorta():
    motor = MotorFalso({"r1": "funda de movil", "r2": "lentejas sin gluten", "r3": "lentejas"})
    cand = [_res(1, "a"), _res(2, "b"), _res(3, "c")]
    res = reordenacion.reordenar(motor, "col", "lentejas sin gluten", cand, top_k=2, modelo="falso")
    assert [r.product_id for r in res] == ["P2", "P3"]
    assert [r.posicion for r in res] == [1, 2]
    assert [r.score for r in res] == [3.0, 1.0]  # el score pasa a ser el del cross-encoder


def test_sin_texto_en_la_coleccion_usa_el_titulo():
    motor = MotorFalso({})
    cand = [_res(1, "funda ipad"), _res(2, "lentejas pardinas")]
    res = reordenacion.reordenar(motor, "col", "lentejas", cand, top_k=2, modelo="falso")
    assert res[0].product_id == "P2"


def test_sin_candidatos_devuelve_lista_vacia():
    assert reordenacion.reordenar(MotorFalso({}), "col", "algo", [], top_k=10, modelo="falso") == []


def test_memo_no_repite_pares_y_da_el_mismo_orden(monkeypatch):
    pares_puntuados = []

    class Contador(CrossEncoderFalso):
        def predict(self, pares, batch_size=32, show_progress_bar=False):
            pares_puntuados.extend(pares)
            return super().predict(pares)

    monkeypatch.setattr(reordenacion, "cargar", lambda modelo: Contador())
    motor = MotorFalso({"r1": "funda de movil", "r2": "lentejas sin gluten", "r3": "lentejas"})
    cand = [_res(1, "a"), _res(2, "b"), _res(3, "c")]
    memo = {}
    sin_memo = reordenacion.reordenar(motor, "col", "lentejas sin gluten", cand, 2, "falso")
    n = len(pares_puntuados)
    con_memo = reordenacion.reordenar(motor, "col", "lentejas sin gluten", cand, 2, "falso", memo)
    otra_vez = reordenacion.reordenar(motor, "col", "lentejas sin gluten", cand[:2], 2, "falso", memo)
    assert sin_memo == con_memo
    assert len(pares_puntuados) == 2 * n  # la tercera llamada no puntúa nada: todo estaba en el memo
    assert [r.product_id for r in otra_vez] == ["P2", "P1"]


def test_primera_etapa_usa_la_busqueda_de_base():
    motor = MotorFalso({})
    reordenacion.primera_etapa(motor, "col", None, "q", 50, "densa", None, marca="NIKE")
    reordenacion.primera_etapa(motor, "col", None, "q", 20, "hibrida", "motor")
    assert motor.llamadas == [("densa", 50, "NIKE"), ("hibrida", 20, None, "motor")]


def _config(**cambios):
    c = {
        "motor": "qdrant", "proveedor": "local", "modelo_embeddings": "e5", "representacion": "completo",
        "coleccion": "col", "candidatos": 50, "barrido_candidatos": [10, 20, 50], "max_longitud": 512,
        "texto_reordenado": "texto",
    }
    return {**c, **cambios}


def test_leer_previo_conserva_lo_ya_evaluado_con_la_misma_configuracion(tmp_path):
    ruta = tmp_path / "r.json"
    assert reordenacion._leer_previo(ruta, _config())["media"] == {}
    previo = reordenacion._leer_previo(ruta, _config())
    previo["media"] = {"densa": {"base": {"ndcg_at_10": 0.5}, "ligero": {"ndcg_at_10": 0.6}}}
    ruta.write_text(json.dumps(previo), encoding="utf-8")
    assert reordenacion._leer_previo(ruta, _config())["media"]["densa"]["ligero"] == {"ndcg_at_10": 0.6}


def test_leer_previo_descarta_otra_configuracion(tmp_path):
    ruta = tmp_path / "r.json"
    previo = reordenacion._leer_previo(ruta, _config())
    previo["media"] = {"densa": {"base": {"ndcg_at_10": 0.5}}}
    ruta.write_text(json.dumps(previo), encoding="utf-8")
    assert reordenacion._leer_previo(ruta, _config(candidatos=20))["media"] == {}
