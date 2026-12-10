"""Genera informe/informe.pdf a partir de informe/informe.md.

Convierte el Markdown a HTML (paquete `markdown`), dibuja los diagramas Mermaid en el
navegador y lo imprime a PDF con Microsoft Edge o Google Chrome en modo headless.

Uso (el paquete `markdown` solo se necesita aquí, así que se carga para esta ejecución):

    uv run --with markdown python scripts/generar_informe.py

Los diagramas Mermaid se dibujan con la biblioteca publicada en jsDelivr: hace falta conexión.

La maquetación se decide aquí, no en el Markdown:

- cada anexo y los comentarios a la configuración empiezan en página nueva;
- la decisión recomendada, una lista, una tabla o una sección de `config.toml` no se parten entre
  páginas, salvo que no quepan en una.
"""
from __future__ import annotations

import html
import posixpath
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
# Destino de los enlaces relativos del informe (ver enlaces_a_github).
REPOSITORIO_WEB = "https://github.com/serpegon11710-byte/pontia-bbdd-vectorial/blob/main/"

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
h3 { font-size: 10.8pt; color: #14304d; margin: 10pt 0 4pt 0; page-break-after: avoid; }
p, li { margin: 3pt 0; }
ul { margin: 3pt 0 3pt 16pt; padding: 0; }
ul, ol, li { break-inside: avoid; }
p:has(+ ul), p:has(+ ol), p:has(+ table) { break-after: avoid; }
.pagina-nueva { break-before: page; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0; font-size: 8.6pt; page-break-inside: avoid; }
th { background: #14304d; color: #fff; text-align: left; padding: 3pt 5pt; }
td { border-bottom: 1px solid #dde3ea; padding: 2.5pt 5pt; vertical-align: top; }
code { font-family: Consolas, monospace; font-size: 8.6pt; background: #f1f4f7; padding: 0 2pt; }
th code { background: transparent; color: inherit; }
div.fichero { margin: 6pt 0; }
pre.seccion { margin: 0; break-inside: avoid; }
.mermaid { text-align: center; margin: 6pt 0; page-break-inside: avoid; }
.mermaid svg { max-height: 8.5cm; }
img { display: block; max-width: 100%; max-height: 8cm; margin: 6pt auto; page-break-inside: avoid; }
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

# Encabezados que empiezan en página nueva.
ENCABEZADOS_EN_PAGINA_NUEVA = re.compile(
    r"<h([23])>(?=Anexo [A-Z]\.|Comentarios a la configuración)"
)
# La sección de la decisión, desde su encabezado hasta el siguiente.
SECCION_DE_DECISION = re.compile(r"<h2>\d+\. Decisión recomendada.*?(?=<h2|\Z)", re.S)


def enlaces_a_github(cuerpo: str) -> str:
    """Los enlaces relativos (`../docs/...`) apuntan al fichero en GitHub.

    Sin esto, el navegador los resuelve contra la carpeta local del HTML y el PDF guarda rutas
    `file:///` del equipo que lo generó, con el nombre del usuario.
    """

    def absoluto(m: re.Match) -> str:
        destino = m.group(1)
        if re.match(r"^[a-z]+:|^#", destino):
            return m.group(0)
        ruta = posixpath.normpath(posixpath.join("informe", destino))
        return f'href="{REPOSITORIO_WEB}{ruta}"'

    return re.sub(r'href="([^"]+)"', absoluto, cuerpo)


def secciones_de_toml(cuerpo: str) -> str:
    """Parte cada bloque TOML por sus secciones, para que una página no corte ninguna."""

    def partir(m: re.Match) -> str:
        trozos = [t for t in re.split(r"(?m)^(?=\[)", m.group(1)) if t]
        bloques = "".join(f'<pre class="seccion"><code>{t}</code></pre>' for t in trozos)
        return f'<div class="fichero">{bloques}</div>'

    return re.sub(r'<pre><code class="language-toml">(.*?)</code></pre>', partir, cuerpo, flags=re.S)


def a_html(texto_md: str) -> str:
    cuerpo = enlaces_a_github(markdown.markdown(texto_md, extensions=["tables", "fenced_code"]))
    cuerpo = ENCABEZADOS_EN_PAGINA_NUEVA.sub(r'<h\1 class="pagina-nueva">', cuerpo)
    cuerpo = secciones_de_toml(cuerpo)
    cuerpo = SECCION_DE_DECISION.sub(lambda m: f'<div style="break-inside: avoid">{m.group(0)}</div>', cuerpo)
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
    # Sin borrar el anterior, un PDF abierto en un visor no se sobrescribe y pasaría por recién generado.
    try:
        PDF_SALIDA.unlink(missing_ok=True)
    except PermissionError:
        sys.exit(f"No se puede sustituir {PDF_SALIDA.name}: está abierto en otro programa.")
    subprocess.run(orden, check=True, timeout=180)
    if not PDF_SALIDA.is_file():
        sys.exit("El navegador terminó sin escribir el PDF.")
    if b"file:///" in PDF_SALIDA.read_bytes():
        sys.exit("El PDF contiene rutas file:/// del equipo: revisar los enlaces del informe.")
    print(f"PDF: {PDF_SALIDA} ({paginas(PDF_SALIDA)} páginas, {PDF_SALIDA.stat().st_size // 1024} KB)")
    print(html.escape("Revisar que el diagrama se ha dibujado (necesita conexión para cargar Mermaid)."))


if __name__ == "__main__":
    main()
