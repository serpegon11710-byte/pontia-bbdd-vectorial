"""Gráficas de la comparación de las 8 configuraciones (2 motores x 2 proveedores x 2 representaciones).

Lee resultados/experimentos/evaluacion__*.json (los escribe `python -m aurum evaluar`) y genera:

- docs/img/comparativa_ndcg.png: nDCG@10 de desarrollo por configuración y motor, con BM25
  de la misma representación como referencia.
- docs/img/comparativa_latencia.png: latencia p50 y p95 de la búsqueda por configuración y motor.
- resultados/experimentos/comparativa_8_configuraciones.json: la tabla con la que se dibujan.

Uso (matplotlib solo se carga para esta ejecución; no es una dependencia del proyecto):

    uv run --with matplotlib python scripts/graficas_comparativa.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
EXPERIMENTOS = RAIZ / "resultados" / "experimentos"
SALIDA = RAIZ / "docs" / "img"

# Colores categóricos en orden fijo (posiciones 1 y 2 de la paleta de referencia) y tintas de texto.
COLOR = {"qdrant": "#257de0", "chroma": "#f47230"}
NOMBRE = {"qdrant": "Qdrant", "chroma": "Chroma"}
TINTA, TINTA_2, REJILLA, REFERENCIA = "#191919", "#666666", "#e6e6e6", "#9c9c9c"
CONFIGS = [("openai", "titulo"), ("openai", "completo"), ("local", "titulo"), ("local", "completo")]
ETIQUETA = {"openai": "OpenAI", "local": "Local (e5)"}


def _leer(ruta: Path) -> dict | None:
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else None


def tabla() -> list[dict]:
    filas = []
    for motor in ["qdrant", "chroma"]:
        prefijo = "" if motor == "qdrant" else "chroma__"
        for prov, rep in CONFIGS:
            e = _leer(EXPERIMENTOS / f"evaluacion__{prefijo}aurum__{prov}__{rep}.json")
            if e is None:
                sys.exit(f"Falta la evaluación de {motor} · {prov} · {rep}: ejecuta antes `python -m aurum evaluar --motor {motor} --proveedor {prov}`")
            filas.append(
                {
                    "motor": motor,
                    "proveedor": prov,
                    "representacion": rep,
                    **{k: e["media"][k] for k in ["ndcg_at_10", "recall_at_10", "mrr_at_10"]},
                    "fidelidad_ann": e["fidelidad_ann"]["solape_medio_top10"],
                    "p50_ms": e["latencia"]["p50_ms"],
                    "p95_ms": e["latencia"]["p95_ms"],
                }
            )
    # Latencia: si existe la medición conjunta (scripts/experimentos/medir_latencia.py), sustituye a la de cada
    # evaluación, porque mide los dos motores en la misma sesión y en igualdad de condiciones.
    conjunta = _leer(EXPERIMENTOS / "latencia_motores.json")
    for f in filas:
        f["latencia_fuente"] = "evaluacion"
        if conjunta:
            for c in conjunta["configuraciones"]:
                if (c["proveedor"], c["representacion"]) == (f["proveedor"], f["representacion"]):
                    f.update(p50_ms=c[f["motor"]]["p50_ms"], p95_ms=c[f["motor"]]["p95_ms"], latencia_fuente="latencia_motores.json")
    for rep in ["titulo", "completo"]:
        b = _leer(EXPERIMENTOS / f"evaluacion__bm25__{rep}.json")
        if b:
            filas.append({"motor": "bm25", "proveedor": None, "representacion": rep, **{k: b["media"][k] for k in ["ndcg_at_10", "recall_at_10", "mrr_at_10"]}})
    return filas


def _ejes(ax, titulo: str, eje_y: str):
    ax.set_title(titulo, loc="left", fontsize=11, color=TINTA, pad=10)
    ax.set_ylabel(eje_y, color=TINTA_2, fontsize=9)
    ax.tick_params(colors=TINTA_2, labelsize=8.5, length=0)
    ax.grid(axis="y", color=REJILLA, linewidth=0.8)
    ax.set_axisbelow(True)
    for lado in ["top", "right", "left"]:
        ax.spines[lado].set_visible(False)
    ax.spines["bottom"].set_color(REFERENCIA)


def dibujar(filas: list[dict]) -> list[Path]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    SALIDA.mkdir(parents=True, exist_ok=True)
    x = range(len(CONFIGS))
    ancho = 0.36
    etiquetas = [f"{ETIQUETA[p]}\n{r}" for p, r in CONFIGS]
    dato = {(f["motor"], f["proveedor"], f["representacion"]): f for f in filas}
    leyenda_motores = [Patch(facecolor=COLOR[m], label=NOMBRE[m]) for m in ["qdrant", "chroma"]]
    rutas = []

    # nDCG@10 por configuración y motor, con BM25 de la misma representación como referencia.
    fig, ax = plt.subplots(figsize=(7.2, 3.6), dpi=200)
    for k, motor in enumerate(["qdrant", "chroma"]):
        valores = [dato[(motor, p, r)]["ndcg_at_10"] for p, r in CONFIGS]
        pos = [i + (k - 0.5) * ancho for i in x]
        ax.bar(pos, valores, width=ancho - 0.03, color=COLOR[motor], edgecolor="white", linewidth=1)
        for xi, v in zip(pos, valores):
            # Dentro de la barra, a media altura: la línea de BM25 cruza la parte alta de las barras.
            ax.text(xi, v / 2, f"{v:.3f}", ha="center", va="center", fontsize=7.5, color="white")
    for i, (_, rep) in enumerate(CONFIGS):
        b = dato.get(("bm25", None, rep))
        if b:
            ax.hlines(b["ndcg_at_10"], i - ancho - 0.05, i + ancho + 0.05, colors=REFERENCIA, linestyles="--", linewidth=1.5)
    ax.set_xticks(list(x), etiquetas)
    ax.set_ylim(0, max(f["ndcg_at_10"] for f in filas) * 1.18)
    _ejes(ax, "nDCG@10 en desarrollo por configuración y motor", "nDCG@10 (8 consultas)")
    ax.legend(handles=leyenda_motores + [Line2D([0], [0], color=REFERENCIA, linestyle="--", linewidth=1.5, label="BM25 (misma representación)")], frameon=False, fontsize=8, loc="upper right", ncol=3, bbox_to_anchor=(1, 1.02))
    fig.tight_layout()
    rutas.append(SALIDA / "comparativa_ndcg.png")
    fig.savefig(rutas[-1], facecolor="white")
    plt.close(fig)

    # Latencia: p50 como barra y p95 como marca sobre ella (misma unidad, un solo eje).
    fig, ax = plt.subplots(figsize=(7.2, 3.6), dpi=200)
    for k, motor in enumerate(["qdrant", "chroma"]):
        p50 = [dato[(motor, p, r)]["p50_ms"] for p, r in CONFIGS]
        p95 = [dato[(motor, p, r)]["p95_ms"] for p, r in CONFIGS]
        pos = [i + (k - 0.5) * ancho for i in x]
        ax.bar(pos, p50, width=ancho - 0.03, color=COLOR[motor], edgecolor="white", linewidth=1)
        ax.scatter(pos, p95, marker="_", s=260, linewidths=2.2, color=TINTA, zorder=3)
        for xi, v in zip(pos, p50):
            ax.text(xi, v / 2, f"{v:.1f}", ha="center", va="center", fontsize=7.5, color="white")
    ax.set_xticks(list(x), etiquetas)
    ax.set_ylim(0, max(f["p95_ms"] for f in filas if "p95_ms" in f) * 1.2)
    _ejes(ax, "Latencia de la búsqueda por configuración y motor", "milisegundos")
    ax.legend(handles=leyenda_motores + [Line2D([0], [0], color=TINTA, marker="_", markersize=14, linestyle="none", markeredgewidth=2.2, label="p95")], frameon=False, fontsize=8, loc="upper right", ncol=3, bbox_to_anchor=(1, 1.02))
    fuente = "medidos en la misma sesión, alternando motores" if all(f.get("latencia_fuente") == "latencia_motores.json" for f in filas if f["motor"] != "bm25") else "medidos en cada evaluación"
    fig.text(0.01, 0.01, f"Barra: mediana (p50); marca: p95; {fuente}.\nVector ya calculado; servidores en Docker, por HTTP, en el mismo equipo.", fontsize=7, color=TINTA_2)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    rutas.append(SALIDA / "comparativa_latencia.png")
    fig.savefig(rutas[-1], facecolor="white")
    plt.close(fig)
    return rutas


def main() -> int:
    filas = tabla()
    (EXPERIMENTOS / "comparativa_8_configuraciones.json").write_text(json.dumps(filas, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    for f in filas:
        if f["motor"] != "bm25":
            print(f"{f['motor']:7} {f['proveedor']:7} {f['representacion']:9} nDCG={f['ndcg_at_10']:.3f} R={f['recall_at_10']:.3f} MRR={f['mrr_at_10']:.3f} fid={f['fidelidad_ann']:.3f} p50={f['p50_ms']:.2f} p95={f['p95_ms']:.2f}")
        else:
            print(f"bm25    -       {f['representacion']:9} nDCG={f['ndcg_at_10']:.3f} R={f['recall_at_10']:.3f} MRR={f['mrr_at_10']:.3f}")
    for r in dibujar(filas):
        print("Escrito", r.relative_to(RAIZ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
