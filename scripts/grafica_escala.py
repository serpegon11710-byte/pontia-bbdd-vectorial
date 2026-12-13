"""Gráfica de cómo crece la latencia con el tamaño del catálogo (entrega 14).

- docs/img/escala_latencia.png: un panel por motor, con la latencia mediana de la búsqueda densa,
  la híbrida en la aplicación (sin optimizar y optimizada) y la híbrida integrada a 1.500, 15.000
  y 150.000 productos. Los dos ejes son logarítmicos y comunes a los cuatro paneles. A 150.000,
  el punto es el del texto repetido.

Lee resultados/experimentos/escala.json (lo escribe scripts/experimentos/medir_escala.py).

Uso (matplotlib solo se carga para esta ejecución; no es una dependencia del proyecto):

    uv run --with matplotlib python scripts/grafica_escala.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ENTRADA = RAIZ / "resultados" / "experimentos" / "escala.json"
SALIDA = RAIZ / "docs" / "img"

MOTORES = [("qdrant", "Qdrant"), ("chroma", "Chroma"), ("opensearch", "OpenSearch"), ("postgres", "PostgreSQL")]
SERIES = [
    ("densa", "Densa sola", "#9c9c9c", "o"),
    ("actual", "Híbrida en la aplicación, sin optimizar", "#f47230", "s"),
    ("todo_combinado", "Híbrida en la aplicación, optimizada", "#257de0", "^"),
    ("integrada", "Híbrida integrada en el motor", "#00b894", "D"),
]
TINTA, TINTA_2, REJILLA, REFERENCIA = "#191919", "#666666", "#e7e7e7", "#9c9c9c"


def puntos(medidas: list[dict], motor: str, variante: str) -> tuple[list[int], list[float]]:
    """Latencia mediana por tamaño; si hay varias pasadas, su media."""
    por_tamano: dict[int, list[float]] = {}
    for f in medidas:
        if f["motor"] == motor and f["texto"] == "repetido" and variante in f["latencia"]:
            por_tamano.setdefault(f["documentos"], []).append(f["latencia"][variante]["todas"]["p50_ms"])
    tamanos = sorted(por_tamano)
    return tamanos, [sum(por_tamano[t]) / len(por_tamano[t]) for t in tamanos]


def dibujar(datos: dict, plt) -> Path:
    from matplotlib.ticker import FuncFormatter, NullLocator

    fig, ejes = plt.subplots(1, len(MOTORES), figsize=(8.8, 3.6), dpi=200, sharey=True)
    for ax, (motor, nombre) in zip(ejes, MOTORES):
        for variante, etiqueta, color, marca in SERIES:
            x, y = puntos(datos["medidas"], motor, variante)
            if x:
                ax.plot(x, y, color=color, marker=marca, markersize=4, linewidth=1.6, label=etiqueta)
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xticks([1500, 15000, 150000], ["1.500", "15.000", "150.000"])
        ax.xaxis.set_minor_locator(NullLocator())
        ax.set_xlim(1000, 230000)
        ax.set_title(nombre, loc="left", fontsize=9.5, color=TINTA)
        ax.tick_params(colors=TINTA_2, labelsize=7, length=0)
        ax.grid(axis="y", color=REJILLA, linewidth=0.8)
        ax.set_axisbelow(True)
        for lado in ["top", "right", "left"]:
            ax.spines[lado].set_visible(False)
        ax.spines["bottom"].set_color(REFERENCIA)
    ejes[0].set_yticks([10, 30, 100, 300, 1000, 2000])
    ejes[0].yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}".replace(",", ".")))
    ejes[0].yaxis.set_minor_locator(NullLocator())
    ejes[0].set_ylabel("Latencia p50 (ms, escala logarítmica)", color=TINTA_2, fontsize=8)
    lineas, etiquetas = max((ax.get_legend_handles_labels() for ax in ejes), key=lambda h: len(h[0]))
    fig.legend(lineas, etiquetas, frameon=False, fontsize=7.5, loc="upper center", ncol=4, bbox_to_anchor=(0.5, 0.995))
    fig.text(0.01, 0.01, "Productos en el catálogo (escala logarítmica). Los 150.000 son el catálogo y 9 copias artificiales: "
             "miden tiempos, no calidad.", fontsize=6.5, color=TINTA_2)
    fig.tight_layout(rect=(0, 0.04, 1, 0.92))
    SALIDA.mkdir(parents=True, exist_ok=True)
    ruta = SALIDA / "escala_latencia.png"
    fig.savefig(ruta, facecolor="white")
    plt.close(fig)
    return ruta


def main() -> int:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if not ENTRADA.exists():
        sys.exit(f"Falta {ENTRADA.relative_to(RAIZ)}: ejecuta antes `python scripts/experimentos/lanzar_escala.py`")
    datos = json.loads(ENTRADA.read_text(encoding="utf-8"))
    print("Escrito", dibujar(datos, plt).relative_to(RAIZ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
