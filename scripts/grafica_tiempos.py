"""Gráfica de las mediciones de tiempo repetidas de la ingesta (entrega 9).

- docs/img/tiempos_ingesta.png: una columna por motor y una fila por medida (escritura en el
  motor y espera de indexación). Cada punto es una repetición: relleno si la representación fue
  la primera de su ejecución, hueco si fue la segunda. La raya es la media.

Lee resultados/experimentos/tiempos_ingesta.json (lo escribe scripts/experimentos/medir_tiempos.py).

Uso (matplotlib solo se carga para esta ejecución; no es una dependencia del proyecto):

    uv run --with matplotlib python scripts/grafica_tiempos.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ENTRADA = RAIZ / "resultados" / "experimentos" / "tiempos_ingesta.json"
SALIDA = RAIZ / "docs" / "img"

# Mismos colores que el resto de gráficas: Qdrant azul, Chroma naranja.
MOTORES = [("qdrant", "Qdrant", "#257de0"), ("chroma", "Chroma", "#f47230")]
MEDIDAS = [
    ("segundos_ingesta", "Escritura en el motor (s)"),
    ("segundos_indexacion", "Espera de indexación (s)"),
]
CONFIGS = [("openai", "titulo"), ("openai", "completo"), ("local", "titulo"), ("local", "completo")]
ETIQUETA = {"openai": "OpenAI", "local": "Local (e5)"}
TINTA, TINTA_2, REJILLA, REFERENCIA = "#191919", "#666666", "#e7e7e7", "#9c9c9c"


def _ejes(ax):
    ax.tick_params(colors=TINTA_2, labelsize=8, length=0)
    ax.grid(axis="y", color=REJILLA, linewidth=0.8)
    ax.set_axisbelow(True)
    for lado in ["top", "right", "left"]:
        ax.spines[lado].set_visible(False)
    ax.spines["bottom"].set_color(REFERENCIA)


def dibujar(datos: dict, plt) -> Path:
    from matplotlib.lines import Line2D

    filas = datos["mediciones"]
    fig, ejes = plt.subplots(len(MEDIDAS), len(MOTORES), figsize=(8.6, 5.6), dpi=200, sharey="row", squeeze=False)
    for i, (medida, nombre_medida) in enumerate(MEDIDAS):
        tope = max(x[medida] for x in filas) * 1.15 or 1
        for j, (motor, nombre_motor, color) in enumerate(MOTORES):
            ax = ejes[i][j]
            for g, (prov, rep) in enumerate(CONFIGS):
                puntos = [x for x in filas if (x["motor"], x["proveedor"], x["representacion"]) == (motor, prov, rep)]
                if not puntos:
                    continue
                for k, x in enumerate(puntos):
                    desplaz = (k - (len(puntos) - 1) / 2) * 0.07
                    primera = x["posicion_en_la_ejecucion"] == 1
                    ax.scatter(g + desplaz, x[medida], s=26, color=color if primera else "white", edgecolor=color, linewidth=1.3, zorder=3)
                media = sum(x[medida] for x in puntos) / len(puntos)
                ax.plot([g - 0.28, g + 0.28], [media, media], color=TINTA, linewidth=1.4, zorder=4)
                ax.text(g + 0.31, media, f"{media:.1f}", va="center", fontsize=6.5, color=TINTA)
            ax.set_xticks(range(len(CONFIGS)), [f"{ETIQUETA[p]}\n{r}" for p, r in CONFIGS])
            ax.set_xlim(-0.5, len(CONFIGS) - 0.3)
            ax.set_ylim(0, tope)
            if i == 0:
                ax.set_title(nombre_motor, loc="left", fontsize=10, color=TINTA)
            if j == 0:
                ax.set_ylabel(nombre_medida, color=TINTA_2, fontsize=8.5)
            _ejes(ax)
    leyenda = [
        Line2D([], [], marker="o", linestyle="", color=TINTA_2, markerfacecolor=TINTA_2, label="Primera representación de su ejecución"),
        Line2D([], [], marker="o", linestyle="", color=TINTA_2, markerfacecolor="white", label="Segunda representación"),
        Line2D([], [], color=TINTA, linewidth=1.4, label="Media"),
    ]
    fig.legend(handles=leyenda, frameon=False, fontsize=7.5, loc="upper center", ncol=3, bbox_to_anchor=(0.5, 0.995))
    fig.text(
        0.01, 0.01,
        f"Ingesta desde cero repetida {datos['repeticiones']} veces por configuración, con los embeddings de la caché. Catálogo completo.",
        fontsize=6.5, color=TINTA_2,
    )
    fig.tight_layout(rect=(0, 0.03, 1, 0.95))
    ruta = SALIDA / "tiempos_ingesta.png"
    fig.savefig(ruta, facecolor="white")
    plt.close(fig)
    return ruta


def main() -> int:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if not ENTRADA.exists():
        sys.exit(f"Falta {ENTRADA.relative_to(RAIZ)}: ejecuta antes `python scripts/experimentos/medir_tiempos.py`")
    datos = json.loads(ENTRADA.read_text(encoding="utf-8"))
    SALIDA.mkdir(parents=True, exist_ok=True)
    print("Escrito", dibujar(datos, plt).relative_to(RAIZ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
