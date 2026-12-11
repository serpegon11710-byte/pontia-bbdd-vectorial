"""Gráfica de la búsqueda híbrida (entrega 6): nDCG@10 de BM25, denso e híbrido (RRF) por configuración.

Lee resultados/experimentos/hibrido__aurum__*.json (los escribe `python -m aurum hibrido`, con
Qdrant) y genera docs/img/comparativa_hibrida.png.

Uso (matplotlib solo se carga para esta ejecución; no es una dependencia del proyecto):

    uv run --with matplotlib python scripts/grafica_hibrida.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
EXPERIMENTOS = RAIZ / "resultados" / "experimentos"
SALIDA = RAIZ / "docs" / "img"

# BM25 es la referencia (gris, como la línea de BM25 de comparativa_ndcg.png); denso e híbrido,
# posiciones 1 y 3 de la paleta categórica (la 2, naranja, ya es Chroma en las otras gráficas).
SISTEMAS = [("bm25", "BM25", "#9c9c9c"), ("denso", "Denso (vectores)", "#257de0"), ("hibrido", "Híbrido (RRF)", "#00b894")]
TINTA, TINTA_2, REJILLA, REFERENCIA = "#191919", "#666666", "#e6e6e6", "#9c9c9c"
CONFIGS = [("openai", "titulo"), ("openai", "completo"), ("local", "titulo"), ("local", "completo")]
ETIQUETA = {"openai": "OpenAI", "local": "Local (e5)"}


def tabla() -> list[dict]:
    filas = []
    for prov, rep in CONFIGS:
        ruta = EXPERIMENTOS / f"hibrido__aurum__{prov}__{rep}.json"
        if not ruta.exists():
            sys.exit(f"Falta {ruta.name}: ejecuta antes `python -m aurum hibrido --proveedor {prov}`")
        h = json.loads(ruta.read_text(encoding="utf-8"))
        filas.append({"proveedor": prov, "representacion": rep, **{s: h["media"][s]["ndcg_at_10"] for s, _, _ in SISTEMAS}})
    return filas


def dibujar(filas: list[dict]) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    SALIDA.mkdir(parents=True, exist_ok=True)
    ancho = 0.26
    fig, ax = plt.subplots(figsize=(7.2, 3.6), dpi=200)
    for k, (s, _, color) in enumerate(SISTEMAS):
        pos = [i + (k - 1) * ancho for i in range(len(filas))]
        valores = [f[s] for f in filas]
        ax.bar(pos, valores, width=ancho - 0.03, color=color, edgecolor="white", linewidth=1)
        for xi, v in zip(pos, valores):
            ax.text(xi, v + 0.012, f"{v:.3f}", ha="center", va="bottom", fontsize=7, color=TINTA)
    ax.set_xticks(range(len(filas)), [f"{ETIQUETA[f['proveedor']]}\n{f['representacion']}" for f in filas])
    ax.set_ylim(0, max(f[s] for f in filas for s, _, _ in SISTEMAS) * 1.25)
    ax.set_title("nDCG@10 en desarrollo: BM25, denso e híbrido (Qdrant)", loc="left", fontsize=11, color=TINTA, pad=10)
    ax.set_ylabel("nDCG@10 (8 consultas)", color=TINTA_2, fontsize=9)
    ax.tick_params(colors=TINTA_2, labelsize=8.5, length=0)
    ax.grid(axis="y", color=REJILLA, linewidth=0.8)
    ax.set_axisbelow(True)
    for lado in ["top", "right", "left"]:
        ax.spines[lado].set_visible(False)
    ax.spines["bottom"].set_color(REFERENCIA)
    ax.legend(handles=[Patch(facecolor=c, label=n) for _, n, c in SISTEMAS], frameon=False, fontsize=8, loc="upper right", ncol=3, bbox_to_anchor=(1, 1.02))
    fig.text(0.01, 0.01, "Híbrido: fusión RRF (k = 60) de los 50 primeros de cada ranking. BM25 sobre el mismo texto que se codifica.", fontsize=7, color=TINTA_2)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    ruta = SALIDA / "comparativa_hibrida.png"
    fig.savefig(ruta, facecolor="white")
    plt.close(fig)
    return ruta


def main() -> int:
    filas = tabla()
    for f in filas:
        print(f"{f['proveedor']:7} {f['representacion']:9} " + " ".join(f"{s}={f[s]:.3f}" for s, _, _ in SISTEMAS))
    print("Escrito", dibujar(filas).relative_to(RAIZ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
