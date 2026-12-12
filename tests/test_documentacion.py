"""Coherencia de la documentación: enlaces relativos, listas del informe y transcripción de config.toml."""

import os
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
# Carpetas que no forman parte de la documentación versionada.
EXCLUIDAS = {".git", ".venv", ".documentacion", ".modelos", ".pytest_cache", "datos", "cache", "resultados", "node_modules"}
ENLACE = re.compile(r"\]\(([^)\s]+)\)")
BLOQUE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
ELEMENTO = re.compile(r"^( *)(?:[-*+]|\d+\.) ")


def _markdown() -> list[Path]:
    return sorted(p for p in RAIZ.rglob("*.md") if not EXCLUIDAS.intersection(p.relative_to(RAIZ).parts))


def _listas_mal_formadas(texto: str) -> list[str]:
    """Listas que el generador del informe (python-markdown) no convierte en listas, aunque GitHub sí.

    Necesita una línea en blanco antes de la lista y 4 espacios de sangría en cada nivel anidado.
    """
    texto = BLOQUE.sub("", texto)
    malas, en_lista, anterior = [], False, ""
    for linea in texto.splitlines():
        elemento = ELEMENTO.match(linea)
        if elemento:
            if not en_lista and anterior.strip() and not anterior.startswith("#"):
                malas.append(f"sin línea en blanco delante: {linea}")
            elif len(elemento.group(1)) % 4:
                malas.append(f"sangría que no es múltiplo de 4: {linea}")
            en_lista = True
        elif linea.strip() and not linea.startswith(" "):
            # Un párrafo tras una línea en blanco cierra la lista; pegado a un elemento, lo continúa.
            en_lista = en_lista and bool(anterior.strip())
        anterior = linea
    return malas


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


@pytest.mark.parametrize("texto, fallos", [
    ("Texto:\n\n- uno\n- dos\n    - anidado\n", 0),
    ("Texto:\n\n1. uno\n   sigue\n2. dos\n\nFin.\n", 0),
    ("## Título\n- uno\n", 0),
    ("```\ntexto\n- no es una lista\n```\n", 0),
    ("Texto:\n- uno\n- dos\n", 1),
    ("Texto:\n\n- uno\n  - anidado\n", 1),
    ("- uno\n\nPárrafo.\n- dos\n", 1),
])
def test_detector_de_listas_mal_formadas(texto: str, fallos: int):
    assert len(_listas_mal_formadas(texto)) == fallos


def test_listas_del_informe():
    malas = _listas_mal_formadas((RAIZ / "informe" / "informe.md").read_text(encoding="utf-8"))
    assert not malas, "En informe/informe.md:\n" + "\n".join(malas)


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
