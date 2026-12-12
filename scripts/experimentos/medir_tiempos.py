"""Mediciones de tiempo repetidas de la ingesta.

Hasta la entrega 8, cada tiempo de ingesta era una sola medición. Este script repite la
ingesta desde cero varias veces por configuración (motor × proveedor × representación) y
resume cada tiempo con su media, mínimo, máximo y desviación típica.

En cada repetición y para cada motor y proveedor:

1. Ejecuta `python -m aurum ingestar --recrear` en un proceso nuevo, como se usa la aplicación.
   Mide la duración del proceso completo (arranque, carga del modelo, lectura del catálogo).
2. Lee los tiempos que la ingesta escribe en resultados/experimentos/ingesta__*.json:
   embeddings, escritura en el motor y espera de indexación.
3. Mide la construcción del índice BM25 de la aplicación (lectura de la colección y
   construcción del índice invertido).

El orden de las representaciones se alterna entre repeticiones (titulo y completo en las
impares; completo y titulo en las pares). Así se distingue el efecto de la representación
del efecto de ir primero.

Los embeddings salen de la caché: si alguna repetición tuvo que calcular textos, se marca,
porque ese tiempo no es comparable con los demás.

Uso:
    python scripts/experimentos/medir_tiempos.py [--repeticiones 5] [--motores qdrant chroma] [--proveedores openai local] [--salida tiempos_ingesta.json]

Salida: resultados/experimentos/tiempos_ingesta.json (entrega 9, Qdrant y Chroma) o la de --salida
(entrega 11: tiempos_ingesta__postgres.json).
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from aurum import config, motores  # noqa: E402
from aurum.ordenes import _entorno, _etiqueta  # noqa: E402

EXPERIMENTOS = RAIZ / "resultados" / "experimentos"
SALIDA = EXPERIMENTOS / "tiempos_ingesta.json"
REPRESENTACIONES = ("titulo", "completo")
MEDIDAS = (
    "segundos_embeddings",
    "segundos_crear_coleccion",
    "segundos_ingesta",
    "segundos_indexacion",
    "segundos_bm25_aplicacion",
)


def resumen(valores: list[float]) -> dict:
    if not valores:
        return {"n": 0}
    return {
        "n": len(valores),
        "media": round(statistics.mean(valores), 2),
        "minimo": round(min(valores), 2),
        "maximo": round(max(valores), 2),
        "desviacion": round(statistics.stdev(valores), 2) if len(valores) > 1 else 0.0,
    }


def medir_bm25(motor_nombre: str, coleccion: str) -> float:
    """Construcción del índice BM25 de la aplicación con un motor recién creado (sin índice guardado)."""
    motor = motores.crear(motor_nombre)
    t0 = time.perf_counter()
    motor.indice_lexico(coleccion)
    return time.perf_counter() - t0


def una_ingesta(motor: str, proveedor: str, orden: list[str]) -> tuple[float, int]:
    cmd = [sys.executable, "-m", "aurum", "ingestar", "--motor", motor, "--proveedor", proveedor, "--recrear", "--representaciones", *orden]
    t0 = time.perf_counter()
    r = subprocess.run(cmd, cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", errors="replace")
    duracion = time.perf_counter() - t0
    if r.returncode != 0:
        print(r.stdout[-2000:], r.stderr[-2000:], sep="\n", file=sys.stderr)
    return duracion, r.returncode


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repeticiones", type=int, default=5)
    ap.add_argument("--motores", nargs="+", default=["qdrant", "chroma"], choices=motores.MOTORES)
    ap.add_argument("--proveedores", nargs="+", default=["openai", "local"])
    ap.add_argument("--salida", default=SALIDA.name, help=f"fichero en resultados/experimentos/ (por defecto, {SALIDA.name})")
    args = ap.parse_args()
    salida = EXPERIMENTOS / args.salida

    filas: list[dict] = []
    inicio = datetime.now().isoformat(timespec="seconds")
    for rep_n in range(1, args.repeticiones + 1):
        orden = list(REPRESENTACIONES) if rep_n % 2 == 1 else list(reversed(REPRESENTACIONES))
        for motor in args.motores:
            for proveedor in args.proveedores:
                hora = datetime.now().isoformat(timespec="seconds")
                duracion, rc = una_ingesta(motor, proveedor, orden)
                print(f"repetición {rep_n} · {motor} · {proveedor} · {'/'.join(orden)}: rc={rc} {duracion:.0f} s", flush=True)
                if rc != 0:
                    return rc
                for posicion, rep in enumerate(orden, start=1):
                    coleccion = config.nombre_coleccion(proveedor, rep)
                    datos = json.loads((EXPERIMENTOS / f"ingesta__{_etiqueta(motor, coleccion)}.json").read_text(encoding="utf-8"))
                    filas.append(
                        {
                            "repeticion": rep_n,
                            "hora": hora,
                            "motor": motor,
                            "proveedor": proveedor,
                            "representacion": rep,
                            "posicion_en_la_ejecucion": posicion,
                            "segundos_proceso": round(duracion, 1),
                            "segundos_embeddings": datos["segundos_embeddings"],
                            "segundos_crear_coleccion": datos["segundos_crear_coleccion"],
                            "segundos_ingesta": datos["segundos_ingesta"],
                            "segundos_indexacion": datos["segundos_indexacion"],
                            "segundos_bm25_aplicacion": round(medir_bm25(motor, coleccion), 2),
                            "textos_calculados": datos["textos_calculados_en_esta_ejecucion"],
                        }
                    )

    configuraciones = []
    for motor in args.motores:
        for proveedor in args.proveedores:
            for rep in REPRESENTACIONES:
                f = [x for x in filas if (x["motor"], x["proveedor"], x["representacion"]) == (motor, proveedor, rep)]
                c = {"motor": motor, "proveedor": proveedor, "representacion": rep}
                for m in MEDIDAS:
                    c[m] = resumen([x[m] for x in f])
                    c[m]["primera"] = resumen([x[m] for x in f if x["posicion_en_la_ejecucion"] == 1])
                    c[m]["segunda"] = resumen([x[m] for x in f if x["posicion_en_la_ejecucion"] == 2])
                configuraciones.append(c)
    # La duración del proceso es una por ingesta (las dos representaciones juntas).
    # El resto es lo que el proceso tarda fuera de las medidas de las dos colecciones:
    # arranque de Python, importaciones, carga del modelo y lectura del catálogo.
    dentro = ("segundos_embeddings", "segundos_crear_coleccion", "segundos_ingesta", "segundos_indexacion")
    procesos = []
    for motor in args.motores:
        for proveedor in args.proveedores:
            proceso, resto = [], []
            for n in range(1, args.repeticiones + 1):
                f = [x for x in filas if (x["motor"], x["proveedor"], x["repeticion"]) == (motor, proveedor, n)]
                if f:
                    proceso.append(f[0]["segundos_proceso"])
                    resto.append(f[0]["segundos_proceso"] - sum(x[m] for x in f for m in dentro))
            procesos.append({"motor": motor, "proveedor": proveedor, "segundos_proceso": resumen(proceso), "segundos_resto": resumen(resto)})

    cache_completa = all(x["textos_calculados"] == 0 for x in filas)
    destino = salida
    resumen_json = {
        "que_mide": (
            "Ingesta desde cero (ingestar --recrear) repetida; embeddings desde la caché. "
            "segundos_embeddings: leer o calcular los vectores; segundos_crear_coleccion: borrar y crear la "
            "colección; segundos_ingesta: escribir en el motor; "
            "segundos_indexacion: esperar a que el motor termine de indexar; segundos_bm25_aplicacion: "
            "leer la colección y construir el índice BM25 de la aplicación; segundos_proceso: el proceso "
            "ingestar completo, con las dos representaciones; segundos_resto: el proceso menos las medidas de "
            "sus dos colecciones (arranque, importaciones, carga del modelo, lectura del catálogo)."
        ),
        "repeticiones": args.repeticiones,
        "orden": "titulo y completo en las repeticiones impares; completo y titulo en las pares",
        "inicio": inicio,
        "fin": datetime.now().isoformat(timespec="seconds"),
        "cache_completa": cache_completa,
        "entorno": {m: {k: v for k, v in _entorno(motores.crear(m)).items() if k != "fecha"} for m in args.motores},
        "configuraciones": configuraciones,
        "procesos": procesos,
        "mediciones": filas,
    }
    EXPERIMENTOS.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(resumen_json, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Escrito {destino.relative_to(RAIZ)} · caché completa: {cache_completa}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
