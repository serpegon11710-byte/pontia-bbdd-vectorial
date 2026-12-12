"""Búsqueda densa filtrada por marca en OpenSearch (filtro dentro de la consulta k-NN, motor faiss).

Los mismos casos que scripts/experimentos/medir_filtro_postgres.py: `propia`, cada consulta filtrada con su
marca, y `ajena`, cada consulta con las marcas de las otras (el vector no tiene relación con el
filtro). Para cada caso anota cuántos resultados devuelve y cuántos coinciden con la búsqueda
exacta; la latencia, por tipo de caso. Escribe
resultados/experimentos/filtro_opensearch__<coleccion>.json. Uso:

    python scripts/experimentos/medir_filtro_opensearch.py [--proveedor openai] [--representacion completo] [--repeticiones 20]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from aurum import config, datos, embeddings, metricas, motores  # noqa: E402

TIPOS = ("propia", "ajena")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--proveedor", default=config.cargar()["embeddings"]["proveedor"])
    p.add_argument("--representacion", default=config.cargar()["representacion"]["final"])
    p.add_argument("--repeticiones", type=int, default=20)
    args = p.parse_args()
    top_k = config.cargar()["busqueda"]["top_k"]
    nombre = config.nombre_coleccion(args.proveedor, args.representacion)
    filtradas = datos.leer_csv("consultas_filtradas.csv")
    vec = embeddings.crear(args.proveedor).codificar(list(filtradas.query_text), "consulta")
    motor = motores.crear("opensearch")

    filas = filtradas.to_dict("records")
    marcas = sorted({f["filter_value"] for f in filas})
    activos = {
        m: motor.cliente.count(index=nombre, body={"query": {"bool": {"filter": [{"term": {"active": True}}, {"term": {"brand": m}}]}}})["count"]
        for m in marcas
    }
    consultas, tiempos = [], {t: [] for t in TIPOS}
    for c, v in zip(filas, vec):
        for marca in marcas:
            tipo = "propia" if marca == c["filter_value"] else "ajena"
            exa = [r.product_id for r in motor.buscar_vector(nombre, v, top_k, marca=marca, exacto=True)]
            res = [r.product_id for r in motor.buscar_vector(nombre, v, top_k, marca=marca)]
            for _ in range(args.repeticiones):
                t0 = time.perf_counter()
                motor.buscar_vector(nombre, v, top_k, marca=marca)
                tiempos[tipo].append((time.perf_counter() - t0) * 1000)
            consultas.append({
                "workload_id": c["workload_id"],
                "tipo": tipo,
                "marca": marca,
                "productos_activos_de_la_marca": activos[marca],
                "resultados": len(res),
                "esperados": len(exa),
                "coinciden_con_exacta": len(set(res) & set(exa)),
            })
    salida = {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "coleccion": nombre,
        "top_k": top_k,
        "hnsw_ef_busqueda": config.cargar()["opensearch"]["hnsw_ef_busqueda"],
        "repeticiones": args.repeticiones,
        "que_mide": "búsqueda densa top-10 con filtro de marca y de activos; latencia con el vector ya calculado",
    }
    for tipo in TIPOS:
        x = [q for q in consultas if q["tipo"] == tipo]
        s = salida[tipo] = {
            "p50_ms": metricas.percentil(tiempos[tipo], 50),
            "p95_ms": metricas.percentil(tiempos[tipo], 95),
            "casos": len(x),
            "listas_cortas": sum(q["resultados"] < q["esperados"] for q in x),
            "vacias": sum(q["resultados"] == 0 for q in x),
            "resultados": sum(q["resultados"] for q in x),
            "esperados": sum(q["esperados"] for q in x),
            "coinciden_con_exacta": sum(q["coinciden_con_exacta"] for q in x),
        }
        print(f"{tipo:6} p50={s['p50_ms']:.1f} ms  cortas={s['listas_cortas']}/{s['casos']} vacias={s['vacias']}  "
              f"resultados={s['resultados']}/{s['esperados']} exactos={s['coinciden_con_exacta']}")
    salida["consultas"] = consultas
    salida["entorno"] = motor.entorno()
    destino = RAIZ / "resultados" / "experimentos" / f"filtro_opensearch__{nombre}.json"
    destino.write_text(json.dumps(salida, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print("Escrito", destino.relative_to(RAIZ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
