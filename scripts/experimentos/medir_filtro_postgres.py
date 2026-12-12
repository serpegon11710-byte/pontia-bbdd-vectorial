"""Búsqueda densa filtrada por marca en PostgreSQL con cada modo de `hnsw.iterative_scan`.

pgvector aplica el `WHERE` después de recorrer el índice HNSW: sin recorrido iterativo
(`off`), el índice devuelve `hnsw.ef_search` candidatos y, si pocos son de la marca pedida, la
lista sale corta. Con `strict_order` o `relaxed_order` (pgvector 0.8), sigue recorriendo el
índice hasta reunir los `top_k` resultados o agotar `hnsw.max_scan_tuples`.

Se miden dos escenarios:

- `planificador`: como funciona la aplicación. Con un índice B-tree sobre la marca, PostgreSQL
  suele leer las filas de la marca y ordenarlas (búsqueda exacta), sin usar el HNSW.
- `hnsw_forzado`: sin el índice de marca (se borra dentro de una transacción que se deshace) y
  con `enable_seqscan = off`, para que el filtro se aplique sobre el recorrido del HNSW.

Y dos tipos de caso: `propia`, cada consulta filtrada con su marca, y `ajena`, cada consulta con
las marcas de las otras (el vector no tiene relación con el filtro, así que entre los vecinos
más próximos apenas hay productos de la marca).

Para cada caso, escenario y modo anota el plan ejecutado, cuántos resultados devuelve y cuántos
coinciden con la búsqueda exacta; la latencia, por tipo de caso. Escribe
resultados/experimentos/filtro_postgres__<coleccion>.json. Uso:

    python scripts/experimentos/medir_filtro_postgres.py [--proveedor openai] [--representacion completo] [--repeticiones 20]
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

MODOS = ("off", "strict_order", "relaxed_order")
TIPOS = ("propia", "ajena")


def plan_ejecutado(motor, nombre: str, vector, top_k: int, marca: str) -> str:
    """Nodos de lectura del plan de la búsqueda filtrada (índice o recorrido de la tabla)."""
    donde, params = motor._filtro(marca)
    v = motores._vector_sql(vector)
    sql = f'SELECT record_id FROM "{nombre}" WHERE {donde} ORDER BY embedding <=> %s::vector LIMIT %s'
    with motor._psycopg.ClientCursor(motor.cliente) as cur:
        cur.execute("EXPLAIN (FORMAT JSON) " + sql, [*params, v, top_k])
        nodos, pendientes = [], [cur.fetchone()[0][0]["Plan"]]
    while pendientes:
        n = pendientes.pop()
        pendientes += n.get("Plans", [])
        if "Scan" in n["Node Type"]:
            nodos.append(f"{n['Node Type']} ({n['Index Name']})" if "Index Name" in n else n["Node Type"])
    return " + ".join(sorted(nodos))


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
    motor = motores.crear("postgres")
    # Sin sentencias preparadas: el plan anotado con EXPLAIN es el mismo que se ejecuta.
    motor.cliente.prepare_threshold = None
    marcas = {m: n for m, n in motor._sql(f'SELECT brand, count(*) FROM "{nombre}" WHERE active GROUP BY brand')}

    filas = filtradas.to_dict("records")
    casos = [
        (c["workload_id"], "propia" if m == c["filter_value"] else "ajena", m, v)
        for c, v in zip(filas, vec)
        for m in sorted({f["filter_value"] for f in filas})
    ]
    exactos = [[r.product_id for r in motor.buscar_vector(nombre, v, top_k, marca=m, exacto=True)] for _, _, m, v in casos]
    salida = {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "coleccion": nombre,
        "top_k": top_k,
        "hnsw_ef_busqueda": config.cargar()["postgres"]["hnsw_ef_busqueda"],
        "productos_activos": sum(marcas.values()),
        "repeticiones": args.repeticiones,
        "que_mide": "búsqueda densa top-10 con filtro de marca y de activos; latencia con el vector ya calculado",
        "escenarios": {},
    }
    indice_marca = nombre.replace("__", "_") + "_marca"

    def medir_modos(escenario: str) -> dict:
        modos = {}
        for modo in MODOS:
            motor._sql(f"SET hnsw.iterative_scan = {modo}")
            consultas, tiempos = [], {t: [] for t in TIPOS}
            for (wid, tipo, marca, v), exa in zip(casos, exactos):
                res = [r.product_id for r in motor.buscar_vector(nombre, v, top_k, marca=marca)]
                for _ in range(args.repeticiones):
                    t0 = time.perf_counter()
                    motor.buscar_vector(nombre, v, top_k, marca=marca)
                    tiempos[tipo].append((time.perf_counter() - t0) * 1000)
                consultas.append({
                    "workload_id": wid,
                    "tipo": tipo,
                    "marca": marca,
                    "productos_activos_de_la_marca": marcas.get(marca, 0),
                    "plan": plan_ejecutado(motor, nombre, v, top_k, marca),
                    "resultados": len(res),
                    "esperados": len(exa),
                    "coinciden_con_exacta": len(set(res) & set(exa)),
                })
            r = modos[modo] = {
                tipo: {
                    "p50_ms": metricas.percentil(tiempos[tipo], 50),
                    "p95_ms": metricas.percentil(tiempos[tipo], 95),
                    "casos": sum(x["tipo"] == tipo for x in consultas),
                    "listas_cortas": sum(x["tipo"] == tipo and x["resultados"] < x["esperados"] for x in consultas),
                    "vacias": sum(x["tipo"] == tipo and x["resultados"] == 0 for x in consultas),
                    "resultados": sum(x["resultados"] for x in consultas if x["tipo"] == tipo),
                    "esperados": sum(x["esperados"] for x in consultas if x["tipo"] == tipo),
                    "coinciden_con_exacta": sum(x["coinciden_con_exacta"] for x in consultas if x["tipo"] == tipo),
                }
                for tipo in TIPOS
            }
            r["consultas"] = consultas
            for tipo in TIPOS:
                s = r[tipo]
                print(f"{escenario:13} {modo:14} {tipo:6} p50={s['p50_ms']:.1f} ms  cortas={s['listas_cortas']}/{s['casos']} vacias={s['vacias']}  "
                      f"resultados={s['resultados']}/{s['esperados']} exactos={s['coinciden_con_exacta']}")
            print(f"{escenario:13} {modo:14} planes: " + " | ".join(sorted({x['plan'] for x in consultas})))
        return modos

    salida["escenarios"]["planificador"] = medir_modos("planificador")
    # El DROP INDEX y los SET LOCAL solo valen dentro de la transacción, que se deshace siempre.
    with motor.cliente.transaction():
        motor._sql(f'DROP INDEX "{indice_marca}"')
        motor._sql("SET LOCAL enable_seqscan = off")
        salida["escenarios"]["hnsw_forzado"] = medir_modos("hnsw_forzado")
        raise motor._psycopg.Rollback()
    motor._sql(f"SET hnsw.iterative_scan = {config.cargar()['postgres']['iterative_scan']}")
    salida["entorno"] = motor.entorno()
    destino = RAIZ / "resultados" / "experimentos" / f"filtro_postgres__{nombre}.json"
    destino.write_text(json.dumps(salida, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print("Escrito", destino.relative_to(RAIZ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
