"""Pruebas de la configuración: variables de entorno que sustituyen valores de config.toml."""

import pytest

from aurum import config


@pytest.fixture
def cfg_limpia(monkeypatch):
    """Recarga la configuración en cada prueba (cargar() la guarda en caché)."""
    for variable in ("AURUM_PROVEEDOR", "AURUM_MOTOR", "CHROMA_URL", "POSTGRES_URL", "OPENSEARCH_URL"):
        monkeypatch.delenv(variable, raising=False)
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


def test_sin_variable_usa_el_motor_del_fichero(cfg_limpia):
    assert config.cargar()["motor"]["por_defecto"] == "qdrant"


@pytest.mark.parametrize("valor, esperado", [("chroma", "chroma"), (" Qdrant", "qdrant"), ("PostgreS", "postgres"), ("OpenSearch", "opensearch")])
def test_aurum_motor_sustituye_al_fichero(cfg_limpia, valor, esperado):
    cfg_limpia.setenv("AURUM_MOTOR", valor)
    assert config.cargar()["motor"]["por_defecto"] == esperado


def test_aurum_motor_no_valido_detiene_con_mensaje(cfg_limpia):
    cfg_limpia.setenv("AURUM_MOTOR", "milvus")
    with pytest.raises(SystemExit, match="AURUM_MOTOR"):
        config.cargar()


def test_chroma_url_sustituye_al_fichero(cfg_limpia):
    cfg_limpia.setenv("CHROMA_URL", "http://chroma:8000")
    assert config.cargar()["chroma"]["url"] == "http://chroma:8000"


def test_postgres_url_sustituye_al_fichero(cfg_limpia):
    cfg_limpia.setenv("POSTGRES_URL", "postgresql://aurum:aurum@postgres:5432/aurum")
    assert config.cargar()["postgres"]["url"] == "postgresql://aurum:aurum@postgres:5432/aurum"


def test_opensearch_url_sustituye_al_fichero(cfg_limpia):
    cfg_limpia.setenv("OPENSEARCH_URL", "http://opensearch:9200")
    assert config.cargar()["opensearch"]["url"] == "http://opensearch:9200"


def test_sin_contrasena_en_los_informes():
    from aurum.motores import _sin_clave

    assert _sin_clave("postgresql://aurum:secreta@localhost:5432/aurum") == "postgresql://aurum:***@localhost:5432/aurum"
    assert _sin_clave("postgresql://localhost/aurum") == "postgresql://localhost/aurum"
