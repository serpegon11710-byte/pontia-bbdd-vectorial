"""Pruebas de datos: IDs, política de nulos y texto codificado."""

import json
import uuid

import pytest

from aurum import config, datos


def test_limpiar_texto_quita_html_y_espacios():
    assert datos.limpiar_texto("Hola<br><br>mundo &amp;  más<p>x</p>") == "Hola mundo & más x"


def test_limpiar_texto_ausente_es_cadena_vacia():
    assert datos.limpiar_texto(None) == ""
    assert datos.limpiar_texto("") == ""


def test_payload_ausentes_son_none_y_tipos_normalizados():
    p = datos.payload_producto({"product_id": "X", "title": "T", "brand": None, "color": None, "locale": "es", "catalog_version": "2", "active": "True"})
    assert p["brand"] is None and p["color"] is None
    assert p["catalog_version"] == 2 and p["active"] is True


def test_representaciones():
    fila = {"title": "Taladro", "brand": "Einhell", "text": "Taladro <b>sin cable</b>"}
    assert datos.texto_producto(fila, "titulo") == "Taladro. Marca: Einhell"
    assert datos.texto_producto({**fila, "brand": None}, "titulo") == "Taladro"
    assert datos.texto_producto(fila, "completo") == "Taladro sin cable"
    with pytest.raises(ValueError):
        datos.texto_producto(fila, "otra")


@pytest.fixture(scope="module")
def muestra():
    try:
        return datos.leer_catalogo(muestra=True)
    except FileNotFoundError:
        pytest.skip("Falta la carpeta datos/")


def test_ids_unicos_y_uuid5_estable(muestra):
    """record_id es único y coincide con UUIDv5(product_id) del contrato del manifiesto."""
    manifiesto = json.loads((config.ruta("datos") / "manifest.json").read_text(encoding="utf-8"))
    espacio = uuid.UUID(manifiesto["selection"]["record_id"].split("namespace=")[1].rstrip(")"))
    assert muestra.record_id.is_unique
    for f in muestra.head(50).itertuples():
        assert f.record_id == str(uuid.uuid5(espacio, f.product_id))


def test_lectura_sin_cadenas_nan(muestra):
    assert not (muestra == "nan").any().any()
    assert not (muestra == "").any().any()
