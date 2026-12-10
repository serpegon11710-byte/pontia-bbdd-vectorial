"""Análisis de errores de ranking sobre las consultas de desarrollo.

Para cada consulta muestra las métricas por configuración y, para la configuración indicada,
el top-10 con su etiqueta ESCI y la posición (en búsqueda exacta, sin ANN) de los productos
Exact que no llegan al top-10. Sirve para atribuir cada fallo a su capa:
representación, índice, datos/filtros o consistencia.

Uso: python scripts/analizar_errores.py [--proveedor openai] [--representacion completo]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aurum import almacen, busqueda, config, datos, embeddings  # noqa: E402

EXP = config.ruta("resultados/experimentos")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--proveedor", default="openai")
    p.add_argument("--representacion", default="completo")
    p.add_argument("--profundidad", type=int, default=200, help="posiciones exactas a explorar")
    a = p.parse_args()

    consultas = datos.leer_csv("consultas_desarrollo.csv")
    rel = datos.leer_csv("relevancias_desarrollo.csv")
    etiquetas = {(r.query_id, r.product_id): r.esci_label for r in rel.itertuples()}
    catalogo = datos.leer_catalogo().set_index("product_id")

    # Métricas por consulta de cada configuración evaluada.
    configs = {}
    for f in sorted(EXP.glob("evaluacion__*.json")):
        if "muestra" in f.stem:
            continue
        configs[f.stem.replace("evaluacion__", "").replace("aurum__", "")] = json.loads(f.read_text(encoding="utf-8"))["por_consulta"]
    print("nDCG@10 por consulta")
    print(f"{'query_id':>8}  " + "  ".join(f"{k[:18]:>18}" for k in configs) + "  consulta")
    for c in consultas.itertuples():
        print(f"{c.query_id:>8}  " + "  ".join(f"{configs[k][c.query_id]['ndcg_at_10']:>18.3f}" for k in configs) + f"  {c.query_text}")

    cliente = almacen.conectar()
    nombre = config.nombre_coleccion(a.proveedor, a.representacion)
    emb = embeddings.crear(a.proveedor)
    for c in consultas.itertuples():
        v = emb.codificar([c.query_text], "consulta")[0]
        exacto = busqueda.buscar_vector(cliente, nombre, v, a.profundidad, exacto=True)
        ann = busqueda.buscar_vector(cliente, nombre, v, 10)
        print(f"\n=== {c.query_id} «{c.query_text}»")
        print("  top-10 ANN igual a exacto:", [r.product_id for r in ann] == [r.product_id for r in exacto[:10]])
        for r in ann:
            print(f"  {r.posicion:2d} {r.score:.3f} [{etiquetas.get((c.query_id, r.product_id), '-')}] {r.product_id} [{r.brand}] {(r.title or '')[:80]}")
        pos = {r.product_id: r.posicion for r in exacto}
        exactos = [pid for (q, pid), e in etiquetas.items() if q == c.query_id and e == "E"]
        fuera = sorted(((pos.get(pid, 10**6), pid) for pid in exactos if pos.get(pid, 10**6) > 10))
        print(f"  Exact juzgados: {len(exactos)}; fuera del top-10: {len(fuera)}")
        for po, pid in fuera[:5]:
            fila = catalogo.loc[pid] if pid in catalogo.index else None
            titulo = (fila["title"] or "")[:80] if fila is not None else "(no está en el catálogo)"
            print(f"    pos exacta {po if po < 10**6 else '>' + str(a.profundidad)}: {pid} [{fila['brand'] if fila is not None else ''}] {titulo}")


if __name__ == "__main__":
    main()
