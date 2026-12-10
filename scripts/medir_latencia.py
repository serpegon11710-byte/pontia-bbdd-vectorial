"""Latencia de búsqueda de Qdrant y Chroma medida en la misma sesión, alternando los motores.

`python -m aurum evaluar` mide la latencia de cada motor cuando se ejecuta; si las dos
evaluaciones se hacen en momentos distintos, la carga del equipo puede pesar más que el motor.
Este script mide los dos motores seguidos, consulta a consulta y alternando el orden, con los
mismos vectores de consulta (de la caché) y sobre colecciones con el mismo contenido.

Escribe resultados/experimentos/latencia_motores.json. Uso:

    python scripts/medir_latencia.py [--repeticiones 20]
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from aurum import config, datos, embeddings, metricas, motores  # noqa: E402

CONFIGS = [("openai", "titulo"), ("openai", "completo"), ("local", "titulo"), ("local", "completo")]


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--repeticiones", type=int, default=20)
    args = p.parse_args()
    top_k = config.cargar()["busqueda"]["top_k"]
    textos = []
    for f in ["consultas_desarrollo.csv", "consultas_evaluacion.csv", "consultas_filtradas.csv"]:
        textos += list(datos.leer_csv(f).query_text)
    m = {"qdrant": motores.crear("qdrant"), "chroma": motores.crear("chroma")}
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
            orden = ["qdrant", "chroma"] if r % 2 == 0 else ["chroma", "qdrant"]
            for v in vec:
                for k in orden:
                    t0 = time.perf_counter()
                    m[k].buscar_vector(nombre, v, top_k)
                    tiempos[k].append((time.perf_counter() - t0) * 1000)
        fila = {"proveedor": prov, "representacion": rep, "coleccion": nombre, "recuentos": recuentos}
        for k, t in tiempos.items():
            fila[k] = {"p50_ms": metricas.percentil(t, 50), "p95_ms": metricas.percentil(t, 95), "mediciones": len(t)}
        resultado["configuraciones"].append(fila)
        print(f"{prov:7} {rep:9} recuentos={recuentos}  Qdrant p50={fila['qdrant']['p50_ms']:.2f} p95={fila['qdrant']['p95_ms']:.2f}  Chroma p50={fila['chroma']['p50_ms']:.2f} p95={fila['chroma']['p95_ms']:.2f}")
    resultado["que_mide"] = "búsqueda top-10 sin filtro con el vector ya calculado; los dos servidores en Docker, por HTTP, en el mismo equipo; motores alternados consulta a consulta"
    resultado["entorno"] = {**m["qdrant"].entorno(), **m["chroma"].entorno(), "motor": "qdrant y chroma"}
    destino = RAIZ / "resultados" / "experimentos" / "latencia_motores.json"
    destino.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print("Escrito", destino.relative_to(RAIZ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
