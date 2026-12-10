"""Genera informe/informe.pdf a partir de informe/informe.md.

Convierte el Markdown a HTML (paquete `markdown`), dibuja los diagramas Mermaid en el
navegador y lo imprime a PDF con Microsoft Edge o Google Chrome en modo headless.

Uso (el paquete `markdown` solo se necesita aquí, así que se carga para esta ejecución):

    uv run --with markdown python scripts/generar_informe.py

Los diagramas Mermaid se dibujan con la biblioteca publicada en jsDelivr: hace falta conexión.
"""
from __future__ import annotations

import html
import re
import shutil
import subprocess
import sys
from pathlib import Path

import markdown

RAIZ = Path(__file__).resolve().parent.parent
ORIGEN = RAIZ / "informe" / "informe.md"
HTML_SALIDA = RAIZ / "informe" / "informe.html"
PDF_SALIDA = RAIZ / "informe" / "informe.pdf"

NAVEGADORES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "msedge",
    "google-chrome",
    "chromium",
]

ESTILO = """
@page { size: A4; margin: 16mm 15mm 16mm 15mm; }
body { font-family: "Segoe UI", Arial, sans-serif; font-size: 9.6pt; line-height: 1.38; color: #1d2733; }
h1 { font-size: 18pt; color: #14304d; margin: 0 0 4pt 0; }
h2 { font-size: 12.5pt; color: #14304d; border-bottom: 1px solid #c9d3de; padding-bottom: 2pt; margin: 14pt 0 5pt 0; page-break-after: avoid; }
p, li { margin: 3pt 0; }
ul { margin: 3pt 0 3pt 16pt; padding: 0; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0; font-size: 8.6pt; page-break-inside: avoid; }
th { background: #14304d; color: #fff; text-align: left; padding: 3pt 5pt; }
td { border-bottom: 1px solid #dde3ea; padding: 2.5pt 5pt; vertical-align: top; }
code { font-family: Consolas, monospace; font-size: 8.6pt; background: #f1f4f7; padding: 0 2pt; }
th code { background: transparent; color: inherit; }
.mermaid { text-align: center; margin: 6pt 0; page-break-inside: avoid; }
.mermaid svg { max-height: 8.5cm; }
"""

PLANTILLA = """<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><title>Informe Aurum Market</title>
<style>{estilo}</style>
<script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>
</head><body>
{cuerpo}
<script>mermaid.initialize({{ startOnLoad: true, theme: "neutral", flowchart: {{ useMaxWidth: true }} }});</script>
</body></html>
"""


def a_html(texto_md: str) -> str:
    cuerpo = markdown.markdown(texto_md, extensions=["tables", "fenced_code"])
    # Los bloques ```mermaid salen como <pre><code class="language-mermaid">; Mermaid espera <div class="mermaid">.
    patron = re.compile(r'<pre><code class="language-mermaid">(.*?)</code></pre>', re.S)
    return patron.sub(lambda m: f'<div class="mermaid">{m.group(1)}</div>', cuerpo)


def navegador() -> str:
    for candidato in NAVEGADORES:
        if Path(candidato).is_file() or shutil.which(candidato):
            return candidato
    sys.exit("No se encuentra Edge ni Chrome para imprimir el PDF.")


def paginas(pdf: Path) -> int:
    datos = pdf.read_bytes()
    return len(re.findall(rb"/Type\s*/Page[^s]", datos))


def main() -> None:
    cuerpo = a_html(ORIGEN.read_text(encoding="utf-8"))
    HTML_SALIDA.write_text(PLANTILLA.format(estilo=ESTILO, cuerpo=cuerpo), encoding="utf-8", newline="\n")
    orden = [
        navegador(), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
        "--virtual-time-budget=15000", f"--print-to-pdf={PDF_SALIDA}", HTML_SALIDA.as_uri(),
    ]
    subprocess.run(orden, check=True, timeout=180)
    if not PDF_SALIDA.is_file():
        sys.exit("El navegador terminó sin escribir el PDF.")
    print(f"PDF: {PDF_SALIDA} ({paginas(PDF_SALIDA)} páginas, {PDF_SALIDA.stat().st_size // 1024} KB)")
    print(html.escape("Revisar que el diagrama se ha dibujado (necesita conexión para cargar Mermaid)."))


if __name__ == "__main__":
    main()
