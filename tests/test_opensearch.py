"""Pruebas de integración con OpenSearch a través de la interfaz común de motores.

Las mismas comprobaciones que test_chroma.py, y además las propias de OpenSearch: el mapeo del
índice, la puntuación convertida en similitud coseno y el filtro dentro de la consulta k-NN.
Usan un índice temporal (aurum__test__*) y un embedder falso. Si OpenSearch no está levantado,
terminan en error cuando es el motor seleccionado (AURUM_MOTOR=opensearch) y se saltan en otro caso.
"""

import uuid

import numpy as np
import pytest

from aurum import almacen, config, datos, motores
from aurum.busqueda import ColeccionVacia

from conftest import motor_no_disponible, productos_falsos


@pytest.fixture
def opensearch():
    try:
        return motores.crear("opensearch")
    except almacen.MotorNoDisponible as e:
        motor_no_disponible("opensearch", e)


@pytest.fixture
def coleccion(opensearch):
    nombre = f"{config.cargar()['qdrant']['prefijo_coleccion']}__test__{uuid.uuid4().hex[:8]}"
    yield nombre
    opensearch.borrar_coleccion(nombre)


@pytest.fixture
def poblada(opensearch, coleccion, embedder):
    prods = productos_falsos(20)
    textos = [datos.texto_producto(f, "completo") for f in prods.to_dict("records")]
    vec = embedder.codificar(textos)
    opensearch.crear_coleccion(coleccion, embedder.dimension)
    opensearch.ingestar(coleccion, prods, vec, textos)
    opensearch.esperar_indexacion(coleccion, len(prods))
    return prods, vec


def test_ingesta_idempotente(opensearch, coleccion, poblada):
    prods, vec = poblada
    opensearch.ingestar(coleccion, prods, vec)  # segunda vez
    assert opensearch.contar(coleccion) == len(prods)


def test_ingesta_por_lotes(opensearch, coleccion, embedder, monkeypatch):
    monkeypatch.setitem(config.cargar()["opensearch"], "lote_ingesta", 3)
    prods = productos_falsos(10)
    vec = embedder.codificar([datos.texto_producto(f, "completo") for f in prods.to_dict("records")])
    opensearch.crear_coleccion(coleccion, embedder.dimension)
    opensearch.ingestar(coleccion, prods, vec)
    assert opensearch.contar(coleccion) == 10


def test_mapeo_del_indice(opensearch, coleccion, poblada):
    campo = opensearch.cliente.indices.get_mapping(index=coleccion)[coleccion]["mappings"]["properties"]["embedding"]
    assert campo["method"]["name"] == "hnsw" and campo["method"]["engine"] == "faiss"
    ajustes = opensearch.cliente.indices.get_settings(index=coleccion)[coleccion]["settings"]["index"]
    assert ajustes["number_of_shards"] == "1" and ajustes["number_of_replicas"] == "0"


def test_dimension_distinta_pide_recrear(opensearch, coleccion, poblada, embedder):
    with pytest.raises(ValueError, match="recrearla"):
        opensearch.crear_coleccion(coleccion, embedder.dimension + 1)


def test_formato_de_resultados(opensearch, coleccion, poblada, embedder):
    res = opensearch.buscar(coleccion, embedder, "Producto de prueba 3", top_k=5, modo="densa")
    assert [r.posicion for r in res] == [1, 2, 3, 4, 5]
    assert len({r.product_id for r in res}) == 5
    assert all(set(r.dict()) >= {"posicion", "product_id", "title", "brand", "score"} for r in res)
    assert all(a.score >= b.score for a, b in zip(res, res[1:]))  # similitud: de mayor a menor


def test_puntuacion_es_la_similitud_coseno(opensearch, coleccion, poblada, embedder):
    """La búsqueda k-NN y la exacta devuelven la similitud coseno, como los demás motores."""
    _, vec = poblada
    consulta = embedder.codificar(["una consulta que no está en los datos"], tipo="consulta")[0]
    q = consulta / np.linalg.norm(consulta)
    esperadas = sorted((float(v @ q / np.linalg.norm(v)) for v in vec), reverse=True)[:5]
    for exacto in (False, True):
        res = opensearch.buscar_vector(coleccion, consulta, 5, exacto=exacto)
        assert [r.score for r in res] == pytest.approx(esperadas, abs=1e-4), f"exacto={exacto}"


def test_filtro_de_marca(opensearch, coleccion, poblada, embedder):
    prods, _ = poblada
    nike = int((prods.brand == "NIKE").sum())
    res = opensearch.buscar(coleccion, embedder, "Producto", top_k=20, marca="NIKE", modo="densa")
    assert len(res) == nike and all(r.brand == "NIKE" for r in res)


def test_filtro_sin_resultados(opensearch, coleccion, poblada, embedder):
    assert opensearch.buscar(coleccion, embedder, "Producto", marca="MarcaInexistente", modo="densa") == []


def test_ausentes_como_none(opensearch, coleccion, poblada):
    prods, _ = poblada
    sin_marca = prods[prods.brand.isna()].record_id.iloc[0]
    p = opensearch.leer(coleccion, [sin_marca])[sin_marca]
    assert p["brand"] is None and p["color"] is None  # nunca "nan" ni ""


def test_coleccion_vacia(opensearch, coleccion, embedder):
    opensearch.crear_coleccion(coleccion, embedder.dimension)
    with pytest.raises(ColeccionVacia):
        opensearch.buscar(coleccion, embedder, "algo", modo="densa")


def test_mutaciones_actualizar_y_borrar(opensearch, coleccion, poblada, embedder):
    prods, _ = poblada
    fila = prods.iloc[0].to_dict()
    nueva = {**fila, "title": "Título revisado", "catalog_version": "2"}
    v = embedder.codificar([datos.texto_producto(nueva, "completo")])[0]
    opensearch.upsert(coleccion, fila["record_id"], v, datos.payload_producto(nueva))
    p = opensearch.leer(coleccion, [fila["record_id"]])[fila["record_id"]]
    assert p["catalog_version"] == 2 and p["title"] == "Título revisado"
    assert opensearch.contar(coleccion) == len(prods)

    opensearch.borrar(coleccion, fila["record_id"])
    assert opensearch.leer(coleccion, [fila["record_id"]]) == {}
    top = opensearch.buscar_vector(coleccion, v, top_k=20)
    assert fila["product_id"] not in [r.product_id for r in top]


def test_textos_y_documentos(opensearch, coleccion, poblada):
    prods, _ = poblada
    rid = prods.record_id.iloc[3]
    assert opensearch.textos(coleccion, [rid])[rid].startswith("Producto de prueba 3")
    docs = opensearch.documentos(coleccion)
    assert len(docs) == len(prods) and all(d.get("texto") for d in docs)


def test_limpieza_desactivada_por_defecto(opensearch, coleccion, poblada):
    assert opensearch.limpiar() == []
    assert opensearch.existe(coleccion)


def test_solo_colecciones_de_la_actividad(opensearch, embedder):
    with pytest.raises(ValueError):
        opensearch.crear_coleccion("otra_coleccion", embedder.dimension)


def test_entorno_y_variantes(opensearch):
    e = opensearch.entorno()
    assert e["motor"] == "opensearch" and e["opensearch_servidor"]
    assert [x for x, _, _ in opensearch.variantes_busqueda()] == ["densa", "hibrida-aplicacion", "hibrida-motor"]
