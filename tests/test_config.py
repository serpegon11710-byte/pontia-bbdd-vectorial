"""Pruebas de la configuración: variables de entorno que sustituyen valores de config.toml."""

import pytest

from aurum import config


@pytest.fixture
def cfg_limpia(monkeypatch):
    """Recarga la configuración en cada prueba (cargar() la guarda en caché)."""
    monkeypatch.delenv("AURUM_PROVEEDOR", raising=False)
    config.cargar.cache_clear()
    yield monkeypatch
    config.cargar.cache_clear()


def test_sin_variable_usa_el_proveedor_del_fichero(cfg_limpia):
    assert config.cargar()["embeddings"]["proveedor"] in ("openai", "local")


@pytest.mark.parametrize("valor, esperado", [("local", "local"), ("OpenAI ", "openai")])
def test_aurum_proveedor_sustituye_al_fichero(cfg_limpia, valor, esperado):
    cfg_limpia.setenv("AURUM_PROVEEDOR", valor)
    assert config.cargar()["embeddings"]["proveedor"] == esperado


def test_aurum_proveedor_no_valido_detiene_con_mensaje(cfg_limpia):
    cfg_limpia.setenv("AURUM_PROVEEDOR", "cohere")
    with pytest.raises(SystemExit, match="AURUM_PROVEEDOR"):
        config.cargar()
