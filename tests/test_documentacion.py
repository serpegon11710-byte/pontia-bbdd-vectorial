"""Coherencia de la documentación: enlaces relativos y transcripción de config.toml."""

import os
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
# Carpetas que no forman parte de la documentación versionada.
EXCLUIDAS = {".git", ".venv", ".documentacion", ".modelos", ".pytest_cache", "datos", "cache", "resultados", "node_modules"}
ENLACE = re.compile(r"\]\(([^)\s]+)\)")
BLOQUE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)


def _markdown() -> list[Path]:
    return sorted(p for p in RAIZ.rglob("*.md") if not EXCLUIDAS.intersection(p.relative_to(RAIZ).parts))


def test_hay_documentos():
    nombres = {p.relative_to(RAIZ).as_posix() for p in _markdown()}
    assert {"README.md", "docs/conclusiones.md", "docs/prueba-docente.md"} <= nombres


@pytest.mark.parametrize("documento", _markdown(), ids=lambda p: p.relative_to(RAIZ).as_posix())
def test_enlaces_relativos_existen(documento: Path):
    # Los bloques de código no contienen enlaces; se quitan para no confundir código con Markdown.
    texto = BLOQUE.sub("", documento.read_text(encoding="utf-8"))
    rotos = []
    for destino in ENLACE.findall(texto):
        if re.match(r"^[a-z][a-z0-9+.-]*:", destino) or destino.startswith("#"):
            continue  # URL absoluta o ancla en el mismo documento
        ruta = destino.split("#", 1)[0]
        if not (documento.parent / ruta).exists():
            rotos.append(destino)
    assert not rotos, f"Enlaces rotos en {documento.relative_to(RAIZ).as_posix()}: {rotos}"


@pytest.mark.skipif(
    os.environ.get("CI") != "true",
    reason="Solo en GitHub Actions: en local, config.toml puede estar cambiado a propósito",
)
def test_transcripcion_de_config_toml():
    conclusiones = (RAIZ / "docs" / "conclusiones.md").read_text(encoding="utf-8")
    bloques = re.findall(r"^```toml\n(.*?)^```", conclusiones, re.MULTILINE | re.DOTALL)
    assert len(bloques) == 1, "docs/conclusiones.md debe tener exactamente un bloque toml"
    config = (RAIZ / "config.toml").read_text(encoding="utf-8")
    assert bloques[0].rstrip("\n") == config.rstrip("\n"), (
        "La transcripción de docs/conclusiones.md no coincide con config.toml"
    )
