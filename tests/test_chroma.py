"""Pruebas de integración con Chroma a través de la interfaz común de motores.

Las mismas comprobaciones que test_qdrant.py: ingesta idempotente y por lotes, formato,
filtros, colección vacía, mutaciones, limpieza y búsqueda exacta. Usan una colección temporal
(aurum__test__*) y un embedder falso. Si Chroma no está levantado, terminan en error cuando es
el motor seleccionado (AURUM_MOTOR=chroma) y se saltan en otro caso.
"""

import uuid

import pytest

from aurum import almacen, config, datos, motores
from aurum.busqueda import ColeccionVacia

from conftest import motor_no_disponible, productos_falsos


@pytest.fixture
def chroma():
    try:
        return motores.crear("chroma")
    except almacen.MotorNoDisponible as e:
        motor_no_disponible("chroma", e)


@pytest.fixture
def coleccion(chroma):
    nombre = f"{config.cargar()['qdrant']['prefijo_coleccion']}__test__{uuid.uuid4().hex[:8]}"
    yield nombre
    if chroma.existe(nombre):
        chroma.cliente.delete_collection(nombre)


@pytest.fixture
def poblada(chroma, coleccion, embedder):
    prods = productos_falsos(20)
    vec = embedder.codificar([datos.texto_producto(f, "completo") for f in prods.to_dict("records")])
    chroma.crear_coleccion(coleccion, embedder.dimension)
    chroma.ingestar(coleccion, prods, vec)
    return prods, vec


def test_ingesta_idempotente(chroma, coleccion, poblada):
    prods, vec = poblada
    chroma.ingestar(coleccion, prods, vec)  # segunda vez
    assert chroma.contar(coleccion) == len(prods)


def test_ingesta_por_lotes(chroma, coleccion, embedder, monkeypatch):
    monkeypatch.setitem(config.cargar()["chroma"], "lote_ingesta", 3)
    prods = productos_falsos(10)
    vec = embedder.codificar([datos.texto_producto(f, "completo") for f in prods.to_dict("records")])
    chroma.crear_coleccion(coleccion, embedder.dimension)
    chroma.ingestar(coleccion, prods, vec)
    assert chroma.contar(coleccion) == 10


def test_formato_de_resultados(chroma, coleccion, poblada, embedder):
    res = chroma.buscar(coleccion, embedder, "Producto de prueba 3", top_k=5, modo="densa")
    assert [r.posicion for r in res] == [1, 2, 3, 4, 5]
    assert len({r.product_id for r in res}) == 5
    assert all(set(r.dict()) >= {"posicion", "product_id", "title", "brand", "score"} for r in res)
    assert all(a.score >= b.score for a, b in zip(res, res[1:]))  # similitud: de mayor a menor


def test_filtro_de_marca(chroma, coleccion, poblada, embedder):
    res = chroma.buscar(coleccion, embedder, "Producto", top_k=10, marca="NIKE", modo="densa")
    assert res and all(r.brand == "NIKE" for r in res)


def test_filtro_sin_resultados(chroma, coleccion, poblada, embedder):
    assert chroma.buscar(coleccion, embedder, "Producto", marca="MarcaInexistente", modo="densa") == []


def test_ausentes_como_none(chroma, coleccion, poblada):
    prods, _ = poblada
    sin_marca = prods[prods.brand.isna()].record_id.iloc[0]
    p = chroma.leer(coleccion, [sin_marca])[sin_marca]
    assert p["brand"] is None and p["color"] is None  # nunca "nan" ni ""


def test_coleccion_vacia(chroma, coleccion, embedder):
    chroma.crear_coleccion(coleccion, embedder.dimension)
    with pytest.raises(ColeccionVacia):
        chroma.buscar(coleccion, embedder, "algo", modo="densa")


def test_mutaciones_actualizar_y_borrar(chroma, coleccion, poblada, embedder):
    prods, _ = poblada
    fila = prods.iloc[0].to_dict()
    nueva = {**fila, "title": "Título revisado", "catalog_version": "2"}
    v = embedder.codificar([datos.texto_producto(nueva, "completo")])[0]
    chroma.upsert(coleccion, fila["record_id"], v, datos.payload_producto(nueva))
    p = chroma.leer(coleccion, [fila["record_id"]])[fila["record_id"]]
    assert p["catalog_version"] == 2 and p["title"] == "Título revisado"
    assert chroma.contar(coleccion) == len(prods)

    chroma.borrar(coleccion, fila["record_id"])
    assert chroma.leer(coleccion, [fila["record_id"]]) == {}
    top = chroma.buscar_vector(coleccion, v, top_k=20)
    assert fila["product_id"] not in [r.product_id for r in top]


def test_busqueda_exacta_coincide(chroma, coleccion, poblada):
    _, vec = poblada
    ann = chroma.buscar_vector(coleccion, vec[0], 5)
    exa = chroma.buscar_vector(coleccion, vec[0], 5, exacto=True)
    assert [r.product_id for r in ann] == [r.product_id for r in exa]
    assert abs(ann[0].score - exa[0].score) < 1e-4


def test_limpieza_desactivada_por_defecto(chroma, coleccion, poblada):
    assert chroma.limpiar() == []
    assert chroma.existe(coleccion)


def test_solo_colecciones_de_la_actividad(chroma, embedder):
    with pytest.raises(ValueError):
        chroma.crear_coleccion("otra_coleccion", embedder.dimension)
