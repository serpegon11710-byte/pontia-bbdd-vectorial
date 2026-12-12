"""Pruebas de la búsqueda híbrida en todos los motores (entregas 8 y 11): el texto ve el estado
actual de la colección (altas, cambios y bajas) y respeta los filtros de marca y de productos activos.

- BM25 en la aplicación: Qdrant, Chroma, PostgreSQL y OpenSearch.
- Integrada en el motor: Qdrant y OpenSearch ("motor") y PostgreSQL ("motor" con pg_search y
  "tsvector"); Chroma da un error claro.
Usan una colección temporal (aurum__test__*) y un embedder falso.
"""

import uuid

import pytest

from aurum import almacen, config, datos, motores

from conftest import motor_no_disponible, productos_falsos

CASOS = [
    ("qdrant", "aplicacion"), ("qdrant", "motor"), ("chroma", "aplicacion"),
    ("postgres", "aplicacion"), ("postgres", "motor"), ("postgres", "tsvector"),
    ("opensearch", "aplicacion"), ("opensearch", "motor"),
]


def _motor(nombre):
    try:
        return motores.crear(nombre)
    except almacen.MotorNoDisponible as e:
        motor_no_disponible(nombre, e)


@pytest.fixture
def entorno(request, embedder):
    nombre_motor, bm25 = request.param
    motor = _motor(nombre_motor)
    coleccion = f"{config.cargar()['qdrant']['prefijo_coleccion']}__test__{uuid.uuid4().hex[:8]}"
    prods = productos_falsos(20)
    prods.loc[3, "title"] = "Taladro percutor sin cable"
    prods.loc[3, "text"] = "Taladro percutor sin cable con batería de litio"
    textos = [datos.texto_producto(f, "completo") for f in prods.to_dict("records")]
    motor.crear_coleccion(coleccion, embedder.dimension)
    motor.ingestar(coleccion, prods, embedder.codificar(textos), textos)
    yield motor, coleccion, bm25, prods
    motor.borrar_coleccion(coleccion)


def _hibrida(motor, coleccion, embedder, consulta, bm25, marca=None, top_k=10):
    v = embedder.codificar([consulta], tipo="consulta")[0]
    return motor.buscar_hibrido(coleccion, v, consulta, top_k, marca=marca, bm25=bm25)


@pytest.mark.parametrize("entorno", CASOS, indirect=True, ids=lambda c: f"{c[0]}-{c[1]}")
def test_bm25_encuentra_por_palabra(entorno, embedder):
    motor, coleccion, bm25, prods = entorno
    ids = motor.buscar_bm25(coleccion, "taladro percutor", 5, bm25=bm25)
    assert ids and ids[0] == prods.loc[3, "product_id"]


@pytest.mark.parametrize("entorno", CASOS, indirect=True, ids=lambda c: f"{c[0]}-{c[1]}")
def test_formato_y_unicos(entorno, embedder):
    motor, coleccion, bm25, _ = entorno
    res = _hibrida(motor, coleccion, embedder, "taladro percutor", bm25, top_k=5)
    assert [r.posicion for r in res] == [1, 2, 3, 4, 5]
    assert len({r.product_id for r in res}) == 5
    assert all(a.score >= b.score for a, b in zip(res, res[1:]))


@pytest.mark.parametrize("entorno", CASOS, indirect=True, ids=lambda c: f"{c[0]}-{c[1]}")
def test_filtro_de_marca(entorno, embedder):
    motor, coleccion, bm25, _ = entorno
    res = _hibrida(motor, coleccion, embedder, "Producto de prueba", bm25, marca="NIKE")
    assert res and all(r.brand == "NIKE" for r in res)
    assert motor.buscar_bm25(coleccion, "Producto", 20, marca="MarcaInexistente", bm25=bm25) == []


@pytest.mark.parametrize("entorno", CASOS, indirect=True, ids=lambda c: f"{c[0]}-{c[1]}")
def test_inactivo_no_aparece(entorno, embedder):
    motor, coleccion, bm25, prods = entorno
    fila = prods.loc[3].to_dict()
    inactivo = {**fila, "active": "False"}
    texto = datos.texto_producto(inactivo, "completo")
    motor.upsert(coleccion, fila["record_id"], embedder.codificar([texto])[0], datos.payload_producto(inactivo, texto))
    assert fila["product_id"] not in motor.buscar_bm25(coleccion, "taladro percutor", 20, bm25=bm25)
    assert fila["product_id"] not in [r.product_id for r in _hibrida(motor, coleccion, embedder, "taladro percutor", bm25)]


@pytest.mark.parametrize("entorno", CASOS, indirect=True, ids=lambda c: f"{c[0]}-{c[1]}")
def test_ve_altas_cambios_y_bajas(entorno, embedder):
    motor, coleccion, bm25, prods = entorno
    # Alta: un producto nuevo se encuentra por su palabra.
    alta = {**prods.loc[0].to_dict(), "record_id": str(uuid.uuid4()), "product_id": "ALTA-1", "title": "Cafetera italiana", "text": "Cafetera italiana de aluminio"}
    texto = datos.texto_producto(alta, "completo")
    motor.upsert(coleccion, alta["record_id"], embedder.codificar([texto])[0], datos.payload_producto(alta, texto))
    assert "ALTA-1" in motor.buscar_bm25(coleccion, "cafetera", 5, bm25=bm25)
    assert "ALTA-1" in [r.product_id for r in _hibrida(motor, coleccion, embedder, "cafetera", bm25)]
    # Cambio: el texto nuevo cuenta y el viejo deja de contar.
    fila = prods.loc[3].to_dict()
    cambio = {**fila, "title": "Lámpara de pie", "text": "Lámpara de pie regulable"}
    texto = datos.texto_producto(cambio, "completo")
    motor.upsert(coleccion, fila["record_id"], embedder.codificar([texto])[0], datos.payload_producto(cambio, texto))
    assert fila["product_id"] in motor.buscar_bm25(coleccion, "lampara", 5, bm25=bm25)
    assert fila["product_id"] not in motor.buscar_bm25(coleccion, "taladro", 5, bm25=bm25)
    # Baja: deja de aparecer.
    motor.borrar(coleccion, alta["record_id"])
    assert "ALTA-1" not in motor.buscar_bm25(coleccion, "cafetera", 5, bm25=bm25)
    assert "ALTA-1" not in [r.product_id for r in _hibrida(motor, coleccion, embedder, "cafetera", bm25)]


@pytest.mark.parametrize("entorno", CASOS, indirect=True, ids=lambda c: f"{c[0]}-{c[1]}")
def test_otro_proceso_ve_el_estado_actual(entorno, embedder):
    """Un motor nuevo (otro proceso) construye su BM25 con lo que hay ahora en la colección."""
    motor, coleccion, bm25, prods = entorno
    motor.borrar(coleccion, prods.loc[3, "record_id"])
    otro = motores.crear(motor.nombre)
    assert prods.loc[3, "product_id"] not in otro.buscar_bm25(coleccion, "taladro percutor", 20, bm25=bm25)


def test_chroma_no_tiene_hibrida_integrada(embedder):
    motor = _motor("chroma")
    with pytest.raises(motores.NoDisponibleEnMotor):
        motor.buscar_hibrido("aurum__no_importa", embedder.codificar(["x"])[0], "x", 10, bm25="motor")
    assert [e for e, _, _ in motor.variantes_busqueda()] == ["densa", "hibrida-aplicacion"]
