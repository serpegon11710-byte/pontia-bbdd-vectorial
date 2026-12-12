"""Gráficas de la reordenación con cross-encoder (entrega 10).

- docs/img/comparativa_reordenacion.png: nDCG@10 de cada búsqueda de base y de la misma búsqueda
  reordenada con cada modelo, en una configuración (por defecto OpenAI · completo), en los dos motores.
- docs/img/latencia_reordenacion.png: lo que añade la reordenación por consulta (p50) con cada modelo,
  en cada motor; se mide sobre los candidatos de la búsqueda densa.

Lee resultados/experimentos/reordenacion__[chroma__]aurum__<proveedor>__<representacion>.json
(los escribe `python -m aurum reordenar`).

Uso (matplotlib solo se carga para esta ejecución; no es una dependencia del proyecto):

    uv run --with matplotlib python scripts/grafica_reordenacion.py [--proveedor openai] [--representacion completo]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
EXPERIMENTOS = RAIZ / "resultados" / "experimentos"
SALIDA = RAIZ / "docs" / "img"

MOTORES = [("qdrant", "Qdrant"), ("chroma", "Chroma")]
BUSQUEDAS = {"densa": "densa", "hibrida-aplicacion": "híbrida · aplicación", "hibrida-motor": "híbrida · integrada"}
# Base en gris; cada modelo, el siguiente color libre de la paleta categórica en orden fijo
# (azul, naranja y aguamarina ya son motores y entornos en las demás gráficas).
GRIS = "#9c9c9c"
COLORES_MODELO = ["#f2a600", "#ee7fac"]
TINTA, TINTA_2, REJILLA, REFERENCIA = "#191919", "#666666", "#e7e7e7", "#9c9c9c"


def _corto(modelo: str) -> str:
    return modelo.split("/")[-1]


def _leer(motor: str, prov: str, rep: str) -> dict:
    ruta = EXPERIMENTOS / f"reordenacion__{'' if motor == 'qdrant' else motor + '__'}aurum__{prov}__{rep}.json"
    if not ruta.exists():
        sys.exit(f"Falta {ruta.name}: ejecuta antes `python -m aurum reordenar --motor {motor} --proveedor {prov}`")
    return json.loads(ruta.read_text(encoding="utf-8"))


def _ejes(ax):
    ax.tick_params(colors=TINTA_2, labelsize=8, length=0)
    ax.grid(axis="y", color=REJILLA, linewidth=0.8)
    ax.set_axisbelow(True)
    for lado in ["top", "right", "left"]:
        ax.spines[lado].set_visible(False)
    ax.spines["bottom"].set_color(REFERENCIA)


def grupos(prov: str, rep: str) -> tuple[list[tuple[str, str, dict]], list[str]]:
    """[(motor, búsqueda, json)] en orden y los modelos evaluados en todas las búsquedas de los dos motores."""
    salida = []
    for motor, _ in MOTORES:
        d = _leer(motor, prov, rep)
        for b in BUSQUEDAS:
            if b in d["media"]:
                salida.append((motor, b, d))
    # Orden fijo (el de config.toml: ligero, fuerte), para que cada modelo conserve su color.
    todos = list(dict.fromkeys(m for _, _, d in salida for m in d["configuracion"]["modelos_reordenacion"]))
    modelos = [m for m in sorted(todos, key=lambda m: "bge" in m) if all(m in d["media"][b] for _, b, d in salida)]
    if not modelos:
        sys.exit("Ningún modelo está evaluado en todas las búsquedas de los dos motores")
    return salida, modelos


def dibujar_calidad(g, modelos, prov, rep, plt) -> Path:
    from matplotlib.patches import Patch

    fig, ax = plt.subplots(figsize=(8.6, 3.6), dpi=200)
    series = [("base", "Sin reordenar", GRIS)] + [(m, _corto(m), COLORES_MODELO[i]) for i, m in enumerate(modelos)]
    ancho = 0.8 / len(series)
    for k, (clave, _, color) in enumerate(series):
        pos = [x + (k - (len(series) - 1) / 2) * ancho for x in range(len(g))]
        valores = [d["media"][b][clave]["ndcg_at_10"] for _, b, d in g]
        ax.bar(pos, valores, width=ancho - 0.03, color=color, edgecolor="white", linewidth=1)
        for x, v in zip(pos, valores):
            ax.text(x, v + 0.01, f"{v:.3f}", ha="center", va="bottom", fontsize=6, color=TINTA)
    ax.set_xticks(range(len(g)), [f"{dict(MOTORES)[m]}\n{BUSQUEDAS[b]}" for m, b, _ in g])
    ax.set_ylim(0, max(d["media"][b][c]["ndcg_at_10"] for _, b, d in g for c, _, _ in series) * 1.2)
    ax.set_ylabel("nDCG@10 (8 consultas)", color=TINTA_2, fontsize=8.5)
    ax.set_title(f"Reordenación de los candidatos · {prov} · {rep}", loc="left", fontsize=10, color=TINTA, pad=22)
    _ejes(ax)
    ax.legend(handles=[Patch(facecolor=c, label=n) for _, n, c in series], frameon=False, fontsize=7.5, loc="upper left", ncol=len(series), bbox_to_anchor=(0, 1.12))
    n = g[0][2]["configuracion"]["candidatos"]
    fig.text(0.01, 0.01, f"El cross-encoder reordena los {n} primeros candidatos de cada búsqueda y se queda con 10.", fontsize=6.5, color=TINTA_2)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    ruta = SALIDA / "comparativa_reordenacion.png"
    fig.savefig(ruta, facecolor="white")
    plt.close(fig)
    return ruta


def dibujar_latencia(g, modelos, prov, rep, plt) -> Path:
    from matplotlib.patches import Patch

    # La latencia solo se mide sobre los candidatos de la búsqueda densa (no depende de la búsqueda de base).
    g = [(m, b, d) for m, b, d in g if b == "densa"]
    fig, ax = plt.subplots(figsize=(6.0, 3.4), dpi=200)
    ancho = 0.8 / len(modelos)
    for k, m in enumerate(modelos):
        pos = [x + (k - (len(modelos) - 1) / 2) * ancho for x in range(len(g))]
        valores = [d["latencia_ms"]["reordenacion"][b][m]["p50"] / 1000 for _, b, d in g]
        ax.bar(pos, valores, width=ancho - 0.03, color=COLORES_MODELO[k], edgecolor="white", linewidth=1)
        for x, v in zip(pos, valores):
            ax.text(x, v * 1.02, f"{v:.1f} s".replace(".", ","), ha="center", va="bottom", fontsize=7, color=TINTA)
    ax.set_xticks(range(len(g)), [dict(MOTORES)[m] for m, _, _ in g])
    ax.set_ylim(0, max(d["latencia_ms"]["reordenacion"]["densa"][m]["p50"] for _, _, d in g for m in modelos) / 1000 * 1.15)
    ax.set_ylabel("p50 añadido por consulta (s)", color=TINTA_2, fontsize=8.5)
    ax.set_title(f"Latencia de la reordenación · {prov} · {rep}", loc="left", fontsize=10, color=TINTA, pad=22)
    _ejes(ax)
    ax.legend(handles=[Patch(facecolor=COLORES_MODELO[i], label=_corto(m)) for i, m in enumerate(modelos)], frameon=False, fontsize=7.5, loc="upper left", ncol=len(modelos), bbox_to_anchor=(0, 1.12))
    n = g[0][2]["configuracion"]["candidatos"]
    fig.text(0.01, 0.01, f"Solo la reordenación de {n} candidatos de la búsqueda densa, en CPU, con el modelo ya cargado.", fontsize=6.5, color=TINTA_2)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    ruta = SALIDA / "latencia_reordenacion.png"
    fig.savefig(ruta, facecolor="white")
    plt.close(fig)
    return ruta


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--proveedor", default="openai")
    ap.add_argument("--representacion", default="completo")
    args = ap.parse_args()

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    SALIDA.mkdir(parents=True, exist_ok=True)
    g, modelos = grupos(args.proveedor, args.representacion)
    print("Escrito", dibujar_calidad(g, modelos, args.proveedor, args.representacion, plt).relative_to(RAIZ))
    print("Escrito", dibujar_latencia(g, modelos, args.proveedor, args.representacion, plt).relative_to(RAIZ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
