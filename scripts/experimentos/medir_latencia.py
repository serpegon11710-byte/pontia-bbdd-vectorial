"""Latencia de búsqueda de los motores medida en la misma sesión, alternando los motores.

`python -m aurum evaluar` mide la latencia de cada motor cuando se ejecuta; si las evaluaciones
se hacen en momentos distintos, la carga del equipo puede pesar más que el motor. Este script
mide los motores seguidos, consulta a consulta y rotando el orden en cada repetición, con los
mismos vectores de consulta (de la caché) y sobre colecciones con el mismo contenido.

Escribe resultados/experimentos/latencia_motores.json (o el fichero de `--salida`). Uso:

    python scripts/experimentos/medir_latencia.py [--repeticiones 20] [--motores qdrant chroma postgres opensearch]
        [--salida latencia_motores__opensearch.json]
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from aurum import config, datos, embeddings, metricas, motores  # noqa: E402

CONFIGS = [("openai", "titulo"), ("openai", "completo"), ("local", "titulo"), ("local", "completo")]


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--repeticiones", type=int, default=20)
    p.add_argument("--motores", nargs="+", default=list(motores.MOTORES), choices=motores.MOTORES)
    p.add_argument("--salida", default="latencia_motores.json")
    args = p.parse_args()
    top_k = config.cargar()["busqueda"]["top_k"]
    textos = []
    for f in ["consultas_desarrollo.csv", "consultas_evaluacion.csv", "consultas_filtradas.csv"]:
        textos += list(datos.leer_csv(f).query_text)
    m = {k: motores.crear(k) for k in args.motores}
    resultado = {"fecha": datetime.now().isoformat(timespec="seconds"), "sistema": platform.platform(), "procesador": platform.processor(), "consultas": len(textos), "repeticiones": args.repeticiones, "top_k": top_k, "configuraciones": []}
    for prov, rep in CONFIGS:
        emb = embeddings.crear(prov)
        vec = emb.codificar(textos, "consulta")
        nombre = config.nombre_coleccion(prov, rep)
        recuentos = {k: x.contar(nombre) for k, x in m.items()}
        for x in m.values():  # calentamiento
            for v in vec[:5]:
                x.buscar_vector(nombre, v, top_k)
        tiempos = {k: [] for k in m}
        for r in range(args.repeticiones):
            # Rotación: cada motor va primero en una de cada len(m) repeticiones.
            orden = list(m)[r % len(m):] + list(m)[: r % len(m)]
            for v in vec:
                for k in orden:
                    t0 = time.perf_counter()
                    m[k].buscar_vector(nombre, v, top_k)
                    tiempos[k].append((time.perf_counter() - t0) * 1000)
        fila = {"proveedor": prov, "representacion": rep, "coleccion": nombre, "recuentos": recuentos}
        for k, t in tiempos.items():
            fila[k] = {"p50_ms": metricas.percentil(t, 50), "p95_ms": metricas.percentil(t, 95), "mediciones": len(t)}
        resultado["configuraciones"].append(fila)
        print(f"{prov:7} {rep:9} recuentos={recuentos}  " + "  ".join(f"{k} p50={fila[k]['p50_ms']:.2f} p95={fila[k]['p95_ms']:.2f}" for k in m))
    resultado["que_mide"] = (
        "búsqueda top-10 sin filtro con el vector ya calculado; los servidores en Docker, en el mismo equipo "
        "(Qdrant, Chroma y OpenSearch por HTTP, PostgreSQL por su protocolo); motores alternados consulta a consulta"
    )
    resultado["motores"] = list(m)
    entorno = {}
    for x in m.values():
        entorno.update(x.entorno())
    resultado["entorno"] = {**entorno, "motor": " y ".join(m)}
    destino = RAIZ / "resultados" / "experimentos" / args.salida
    destino.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print("Escrito", destino.relative_to(RAIZ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
