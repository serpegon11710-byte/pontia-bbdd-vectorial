"""Gráficas de la búsqueda híbrida (entregas 6 y 8) en los tres entornos.

- docs/img/comparativa_hibrida.png: nDCG@10 de la híbrida en dos paneles, uno por comparación:
  1. Qdrant frente a Chroma, los dos con el BM25 en la aplicación (mismo código: decide el motor).
  2. Qdrant con el BM25 en la aplicación frente a Qdrant con todo integrado (mismo motor).
  La raya gris de cada grupo es la búsqueda densa de Qdrant, como referencia.
- docs/img/latencia_hibrida.png: latencia p50 de la búsqueda híbrida completa en cada entorno.

Lee resultados/experimentos/hibrido__[chroma__]aurum__*.json (los escribe `python -m aurum hibrido`).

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

# El color sigue al entorno en las dos gráficas: Qdrant azul y Chroma naranja, como en las
# gráficas de motores; Qdrant integrado, el tercer color de la paleta categórica.
ENTORNOS = [
    ("qdrant", "hibrido", "Qdrant · BM25 en la aplicación", "#257de0"),
    ("chroma", "hibrido", "Chroma · BM25 en la aplicación", "#f47230"),
    ("qdrant", "hibrido_motor", "Qdrant · BM25 integrado", "#00b894"),
]
PANELES = [
    ("Motores con el mismo código", [0, 1]),
    ("Qdrant: aplicación frente a integrado", [0, 2]),
]
TINTA, TINTA_2, REJILLA, REFERENCIA = "#191919", "#666666", "#e7e7e7", "#9c9c9c"
CONFIGS = [("openai", "titulo"), ("openai", "completo"), ("local", "titulo"), ("local", "completo")]
ETIQUETA = {"openai": "OpenAI", "local": "Local (e5)"}


def _leer(motor: str, prov: str, rep: str) -> dict:
    ruta = EXPERIMENTOS / f"hibrido__{'' if motor == 'qdrant' else motor + '__'}aurum__{prov}__{rep}.json"
    if not ruta.exists():
        sys.exit(f"Falta {ruta.name}: ejecuta antes `python -m aurum hibrido --motor {motor} --proveedor {prov}`")
    return json.loads(ruta.read_text(encoding="utf-8"))


def tabla() -> list[dict]:
    filas = []
    for prov, rep in CONFIGS:
        q, c = _leer("qdrant", prov, rep), _leer("chroma", prov, rep)
        datos = {"qdrant": q, "chroma": c}
        fila = {"proveedor": prov, "representacion": rep, "denso": q["media"]["denso"]["ndcg_at_10"]}
        for i, (motor, sistema, _, _) in enumerate(ENTORNOS):
            fila[f"ndcg_{i}"] = datos[motor]["media"][sistema]["ndcg_at_10"]
            fila[f"p50_{i}"] = datos[motor]["latencia_ms"][sistema]["p50"]
        filas.append(fila)
    return filas


def _ejes(ax):
    ax.tick_params(colors=TINTA_2, labelsize=8, length=0)
    ax.grid(axis="y", color=REJILLA, linewidth=0.8)
    ax.set_axisbelow(True)
    for lado in ["top", "right", "left"]:
        ax.spines[lado].set_visible(False)
    ax.spines["bottom"].set_color(REFERENCIA)


def dibujar_calidad(filas: list[dict], plt) -> Path:
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    fig, ejes = plt.subplots(1, 2, figsize=(8.6, 3.7), dpi=200, sharey=True)
    tope = max(max(f[f"ndcg_{i}"] for i in range(3)) for f in filas) * 1.22
    ancho = 0.36
    for ax, (titulo, indices) in zip(ejes, PANELES):
        for k, i in enumerate(indices):
            pos = [g + (k - 0.5) * ancho for g in range(len(filas))]
            valores = [f[f"ndcg_{i}"] for f in filas]
            ax.bar(pos, valores, width=ancho - 0.04, color=ENTORNOS[i][3], edgecolor="white", linewidth=1)
            for x, v in zip(pos, valores):
                ax.text(x, v + 0.01, f"{v:.3f}", ha="center", va="bottom", fontsize=6.5, color=TINTA)
        for g, f in enumerate(filas):  # referencia: denso de Qdrant
            ax.plot([g - ancho, g + ancho], [f["denso"]] * 2, color=REFERENCIA, linewidth=1.6)
        ax.set_xticks(range(len(filas)), [f"{ETIQUETA[f['proveedor']]}\n{f['representacion']}" for f in filas])
        ax.set_ylim(0, tope)
        ax.set_title(titulo, loc="left", fontsize=9.5, color=TINTA)
        _ejes(ax)
    ejes[0].set_ylabel("nDCG@10 (8 consultas)", color=TINTA_2, fontsize=8.5)
    leyenda = [Patch(facecolor=c, label=n) for _, _, n, c in ENTORNOS] + [Line2D([], [], color=REFERENCIA, linewidth=1.6, label="Denso (Qdrant)")]
    fig.legend(handles=leyenda, frameon=False, fontsize=7.5, loc="upper center", ncol=4, bbox_to_anchor=(0.5, 0.995))
    fig.text(0.01, 0.01, "Híbrida: fusión RRF (k = 60) de los 50 primeros de cada ranking, sobre el catálogo inicial. Mismos vectores en los dos motores.", fontsize=6.5, color=TINTA_2)
    fig.tight_layout(rect=(0, 0.04, 1, 0.92))
    ruta = SALIDA / "comparativa_hibrida.png"
    fig.savefig(ruta, facecolor="white")
    plt.close(fig)
    return ruta


def dibujar_latencia(filas: list[dict], plt) -> Path:
    from matplotlib.patches import Patch

    fig, ax = plt.subplots(figsize=(7.2, 3.4), dpi=200)
    ancho = 0.26
    for k, (_, _, _, color) in enumerate(ENTORNOS):
        pos = [g + (k - 1) * ancho for g in range(len(filas))]
        valores = [f[f"p50_{k}"] for f in filas]
        ax.bar(pos, valores, width=ancho - 0.03, color=color, edgecolor="white", linewidth=1)
        for x, v in zip(pos, valores):
            ax.text(x, v * 1.02, f"{v:.0f}", ha="center", va="bottom", fontsize=6.5, color=TINTA)
    ax.set_xticks(range(len(filas)), [f"{ETIQUETA[f['proveedor']]}\n{f['representacion']}" for f in filas])
    ax.set_ylim(0, max(f[f"p50_{k}"] for f in filas for k in range(3)) * 1.2)
    ax.set_ylabel("p50 de la búsqueda híbrida (ms)", color=TINTA_2, fontsize=8.5)
    ax.set_title("Latencia de la búsqueda híbrida completa", loc="left", fontsize=10, color=TINTA, pad=22)
    _ejes(ax)
    ax.legend(handles=[Patch(facecolor=c, label=n) for _, _, n, c in ENTORNOS], frameon=False, fontsize=7.5, loc="upper left", ncol=3, bbox_to_anchor=(0, 1.1))
    fig.text(0.01, 0.01, "Con el vector de la consulta ya calculado; 80 mediciones por barra. El índice BM25 de la aplicación ya estaba construido.", fontsize=6.5, color=TINTA_2)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    ruta = SALIDA / "latencia_hibrida.png"
    fig.savefig(ruta, facecolor="white")
    plt.close(fig)
    return ruta


def main() -> int:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    SALIDA.mkdir(parents=True, exist_ok=True)
    filas = tabla()
    for f in filas:
        print(
            f"{f['proveedor']:7} {f['representacion']:9} denso={f['denso']:.3f} "
            + " ".join(f"[{ENTORNOS[i][2]}] nDCG={f[f'ndcg_{i}']:.3f} p50={f[f'p50_{i}']:.1f}ms" for i in range(3))
        )
    print("Escrito", dibujar_calidad(filas, plt).relative_to(RAIZ))
    print("Escrito", dibujar_latencia(filas, plt).relative_to(RAIZ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
