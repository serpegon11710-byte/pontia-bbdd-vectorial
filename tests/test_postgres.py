"""Pruebas de integración con PostgreSQL (pgvector y pg_search) a través de la interfaz común de motores.

Las mismas comprobaciones que test_chroma.py, y además las propias de PostgreSQL: los índices,
el filtro con el recorrido iterativo de HNSW, la URL sin contraseña en los informes y el modo
sin pg_search (como en un servicio gestionado que no lo ofrece). Usan una tabla temporal
(aurum__test__*) y un embedder falso. Si PostgreSQL no está levantado, terminan en error cuando
es el motor seleccionado (AURUM_MOTOR=postgres) y se saltan en otro caso.
"""

import uuid

import pytest

from aurum import almacen, config, datos, motores
from aurum.busqueda import ColeccionVacia

from conftest import motor_no_disponible, productos_falsos


@pytest.fixture
def postgres():
    try:
        return motores.crear("postgres")
    except almacen.MotorNoDisponible as e:
        motor_no_disponible("postgres", e)


@pytest.fixture
def coleccion(postgres):
    nombre = f"{config.cargar()['qdrant']['prefijo_coleccion']}__test__{uuid.uuid4().hex[:8]}"
    yield nombre
    postgres.borrar_coleccion(nombre)


@pytest.fixture
def poblada(postgres, coleccion, embedder):
    prods = productos_falsos(20)
    textos = [datos.texto_producto(f, "completo") for f in prods.to_dict("records")]
    vec = embedder.codificar(textos)
    postgres.crear_coleccion(coleccion, embedder.dimension)
    postgres.ingestar(coleccion, prods, vec, textos)
    postgres.esperar_indexacion(coleccion, len(prods))
    return prods, vec


def test_ingesta_idempotente(postgres, coleccion, poblada):
    prods, vec = poblada
    postgres.ingestar(coleccion, prods, vec)  # segunda vez
    assert postgres.contar(coleccion) == len(prods)


def test_ingesta_por_lotes(postgres, coleccion, embedder, monkeypatch):
    monkeypatch.setitem(config.cargar()["postgres"], "lote_ingesta", 3)
    prods = productos_falsos(10)
    vec = embedder.codificar([datos.texto_producto(f, "completo") for f in prods.to_dict("records")])
    postgres.crear_coleccion(coleccion, embedder.dimension)
    postgres.ingestar(coleccion, prods, vec)
    assert postgres.contar(coleccion) == 10


def test_indices_creados(postgres, coleccion, poblada):
    estado = postgres.esperar_indexacion(coleccion, 20)  # segunda vez: ya existen, no falla
    esperados = {"hnsw", "marca", "tsvector"} | ({"bm25"} if postgres.pg_search else set())
    assert set(estado["segundos_por_indice"]) == esperados
    metodos = {r[0] for r in postgres._sql(
        "SELECT am.amname FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid JOIN pg_am am ON am.oid = c.relam "
        "WHERE i.indrelid = %s::regclass", (f'"{coleccion}"',))}
    assert {"hnsw", "gin", "btree"} <= metodos
    assert ("bm25" in metodos) == postgres.pg_search


def test_vector_dentro_de_la_fila(postgres, coleccion, poblada):
    """Sin TOAST para el vector: si no, el planificador subestima el recorrido de la tabla y no usa el HNSW."""
    almacenamiento = postgres._sql(
        "SELECT attstorage FROM pg_attribute WHERE attrelid = %s::regclass AND attname = 'embedding'", (f'"{coleccion}"',)
    )[0][0]
    assert almacenamiento == "p"


def test_dimension_distinta_pide_recrear(postgres, coleccion, poblada, embedder):
    with pytest.raises(ValueError, match="recrearla"):
        postgres.crear_coleccion(coleccion, embedder.dimension + 1)


def test_formato_de_resultados(postgres, coleccion, poblada, embedder):
    res = postgres.buscar(coleccion, embedder, "Producto de prueba 3", top_k=5, modo="densa")
    assert [r.posicion for r in res] == [1, 2, 3, 4, 5]
    assert len({r.product_id for r in res}) == 5
    assert all(set(r.dict()) >= {"posicion", "product_id", "title", "brand", "score"} for r in res)
    assert all(a.score >= b.score for a, b in zip(res, res[1:]))  # similitud: de mayor a menor


def test_filtro_de_marca(postgres, coleccion, poblada, embedder):
    res = postgres.buscar(coleccion, embedder, "Producto", top_k=10, marca="NIKE", modo="densa")
    assert res and all(r.brand == "NIKE" for r in res)


def test_filtro_devuelve_todos_los_de_la_marca(postgres, coleccion, poblada, embedder):
    """Con el recorrido iterativo de HNSW, el filtro no deja la lista corta: hay 7 activos de NIKE."""
    prods, _ = poblada
    nike = int((prods.brand == "NIKE").sum())
    res = postgres.buscar(coleccion, embedder, "Producto", top_k=20, marca="NIKE", modo="densa")
    assert len(res) == nike


def test_filtro_sin_resultados(postgres, coleccion, poblada, embedder):
    assert postgres.buscar(coleccion, embedder, "Producto", marca="MarcaInexistente", modo="densa") == []


def test_ausentes_como_none(postgres, coleccion, poblada):
    prods, _ = poblada
    sin_marca = prods[prods.brand.isna()].record_id.iloc[0]
    p = postgres.leer(coleccion, [sin_marca])[sin_marca]
    assert p["brand"] is None and p["color"] is None  # nunca "nan" ni ""


def test_coleccion_vacia(postgres, coleccion, embedder):
    postgres.crear_coleccion(coleccion, embedder.dimension)
    with pytest.raises(ColeccionVacia):
        postgres.buscar(coleccion, embedder, "algo", modo="densa")


def test_mutaciones_actualizar_y_borrar(postgres, coleccion, poblada, embedder):
    prods, _ = poblada
    fila = prods.iloc[0].to_dict()
    nueva = {**fila, "title": "Título revisado", "catalog_version": "2"}
    v = embedder.codificar([datos.texto_producto(nueva, "completo")])[0]
    postgres.upsert(coleccion, fila["record_id"], v, datos.payload_producto(nueva))
    p = postgres.leer(coleccion, [fila["record_id"]])[fila["record_id"]]
    assert p["catalog_version"] == 2 and p["title"] == "Título revisado"
    assert postgres.contar(coleccion) == len(prods)

    postgres.borrar(coleccion, fila["record_id"])
    assert postgres.leer(coleccion, [fila["record_id"]]) == {}
    top = postgres.buscar_vector(coleccion, v, top_k=20)
    assert fila["product_id"] not in [r.product_id for r in top]


def test_busqueda_exacta_coincide(postgres, coleccion, poblada):
    _, vec = poblada
    ann = postgres.buscar_vector(coleccion, vec[0], 5)
    exa = postgres.buscar_vector(coleccion, vec[0], 5, exacto=True)
    assert [r.product_id for r in ann] == [r.product_id for r in exa]
    assert abs(ann[0].score - exa[0].score) < 1e-4


def test_textos_y_documentos(postgres, coleccion, poblada):
    prods, _ = poblada
    rid = prods.record_id.iloc[3]
    assert postgres.textos(coleccion, [rid])[rid].startswith("Producto de prueba 3")
    docs = postgres.documentos(coleccion)
    assert len(docs) == len(prods) and all(d.get("texto") for d in docs)


def test_limpieza_desactivada_por_defecto(postgres, coleccion, poblada):
    assert postgres.limpiar() == []
    assert postgres.existe(coleccion)


def test_solo_colecciones_de_la_actividad(postgres, embedder):
    with pytest.raises(ValueError):
        postgres.crear_coleccion("otra_coleccion", embedder.dimension)


def test_entorno_sin_contrasena(postgres):
    from urllib.parse import urlparse

    e = postgres.entorno()
    assert e["motor"] == "postgres" and e["pgvector"]
    clave = urlparse(config.cargar()["postgres"]["url"]).password
    if clave:
        assert f":{clave}@" not in e["postgres_url"]


def test_variantes_segun_pg_search(postgres, monkeypatch):
    if postgres.pg_search:
        assert [e for e, _, _ in postgres.variantes_busqueda()] == ["densa", "hibrida-aplicacion", "hibrida-motor", "hibrida-tsvector"]
    # Sin pg_search (como en un servicio gestionado que no lo ofrece): solo tsvector.
    monkeypatch.setitem(config.cargar()["postgres"], "pg_search", False)
    sin = motores.crear("postgres")
    assert [e for e, _, _ in sin.variantes_busqueda()] == ["densa", "hibrida-aplicacion", "hibrida-tsvector"]
    with pytest.raises(motores.NoDisponibleEnMotor):
        sin.buscar_bm25("aurum__no_importa", "x", 5, bm25="motor")
