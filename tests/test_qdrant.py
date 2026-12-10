"""Pruebas de integración con Qdrant: ingesta idempotente, filtros, mutaciones y formato.

Usan una colección temporal (aurum__test__*) y un embedder falso; se saltan si Qdrant no está levantado.
"""

import pytest
from qdrant_client import models

from aurum import almacen, busqueda, datos

from conftest import productos_falsos


@pytest.fixture
def poblada(qdrant, coleccion, embedder):
    prods = productos_falsos(20)
    vec = embedder.codificar([datos.texto_producto(f, "completo") for f in prods.to_dict("records")])
    almacen.crear_coleccion(qdrant, coleccion, embedder.dimension)
    almacen.ingestar(qdrant, coleccion, prods, vec)
    return prods, vec


def test_ingesta_idempotente(qdrant, coleccion, poblada):
    prods, vec = poblada
    almacen.ingestar(qdrant, coleccion, prods, vec)  # segunda vez
    assert qdrant.count(coleccion, exact=True).count == len(prods)


def test_ingesta_por_lotes(qdrant, coleccion, embedder, monkeypatch):
    from aurum import config

    monkeypatch.setitem(config.cargar()["qdrant"], "lote_ingesta", 3)
    prods = productos_falsos(10)
    vec = embedder.codificar([datos.texto_producto(f, "completo") for f in prods.to_dict("records")])
    almacen.crear_coleccion(qdrant, coleccion, embedder.dimension)
    almacen.ingestar(qdrant, coleccion, prods, vec)
    assert qdrant.count(coleccion, exact=True).count == 10


def test_formato_de_resultados(qdrant, coleccion, poblada, embedder):
    res = busqueda.buscar(qdrant, coleccion, embedder, "Producto de prueba 3", top_k=5)
    assert [r.posicion for r in res] == [1, 2, 3, 4, 5]
    assert len({r.product_id for r in res}) == 5
    assert all(set(r.dict()) >= {"posicion", "product_id", "title", "brand", "score"} for r in res)
    assert all(a.score >= b.score for a, b in zip(res, res[1:]))  # similitud: de mayor a menor


def test_filtro_de_marca(qdrant, coleccion, poblada, embedder):
    res = busqueda.buscar(qdrant, coleccion, embedder, "Producto", top_k=10, marca="NIKE")
    assert res and all(r.brand == "NIKE" for r in res)


def test_filtro_sin_resultados(qdrant, coleccion, poblada, embedder):
    assert busqueda.buscar(qdrant, coleccion, embedder, "Producto", marca="MarcaInexistente") == []


def test_coleccion_vacia(qdrant, coleccion, embedder):
    almacen.crear_coleccion(qdrant, coleccion, embedder.dimension)
    with pytest.raises(busqueda.ColeccionVacia):
        busqueda.buscar(qdrant, coleccion, embedder, "algo")


def test_mutaciones_actualizar_y_borrar(qdrant, coleccion, poblada, embedder):
    prods, vec = poblada
    fila = prods.iloc[0].to_dict()
    nueva = {**fila, "title": "Título revisado", "catalog_version": "2"}
    v = embedder.codificar([datos.texto_producto(nueva, "completo")])[0]
    qdrant.upsert(coleccion, points=[models.PointStruct(id=fila["record_id"], vector=v.tolist(), payload=datos.payload_producto(nueva))], wait=True)
    p = qdrant.retrieve(coleccion, ids=[fila["record_id"]], with_payload=True)[0]
    assert p.payload["catalog_version"] == 2 and p.payload["title"] == "Título revisado"
    assert qdrant.count(coleccion, exact=True).count == len(prods)

    qdrant.delete(coleccion, points_selector=models.PointIdsList(points=[fila["record_id"]]), wait=True)
    assert qdrant.retrieve(coleccion, ids=[fila["record_id"]]) == []
    top = busqueda.buscar_vector(qdrant, coleccion, v, top_k=20)
    assert fila["product_id"] not in [r.product_id for r in top]


def test_limpieza_desactivada_por_defecto(qdrant, coleccion, poblada):
    assert almacen.limpiar(qdrant) == []
    assert qdrant.collection_exists(coleccion)


def test_solo_colecciones_de_la_actividad(qdrant, embedder):
    with pytest.raises(ValueError):
        almacen.crear_coleccion(qdrant, "otra_coleccion", embedder.dimension)
