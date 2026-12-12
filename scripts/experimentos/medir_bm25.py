"""Experimento: cuánto se puede acelerar la búsqueda híbrida con el BM25 en la aplicación.

Pregunta: la híbrida de la aplicación tarda casi el doble que la integrada y construye su índice
BM25 en cada proceso. ¿Qué parte del tiempo se va en cada paso y cuánto quita cada optimización,
sola y combinada, sin cambiar el ranking?

No modifica las colecciones ni el código de la aplicación: las variantes viven en este script.

    python scripts/experimentos/medir_bm25.py [--motores qdrant chroma]
        [--representaciones titulo completo] [--repeticiones 20] [--salida bm25_variantes.json]

Escribe resultados/experimentos/bm25_variantes.json. Guarda cada pareja de motor y representación
al terminarla; al repetir con otras, conserva las ya medidas.
"""

from __future__ import annotations

import argparse
import json
import math
import pickle
import platform
import sys
import tempfile
import time
import tracemalloc
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from aurum import config, datos, embeddings, lexico, metricas, motores  # noqa: E402
from aurum.hibrido import IndiceLexico, rrf  # noqa: E402

PROVEEDOR = "openai"  # solo cambia los vectores de la búsqueda densa; el BM25 es el mismo
ACTUALIZADOS = 100  # documentos que se borran y se vuelven a añadir en la prueba incremental
ARRANQUES = 5  # veces que se repite cada medida de arranque y de disco


class BM25Incremental:
    """El mismo Okapi BM25 de aurum/lexico.py, pero que admite altas y bajas de un documento."""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.postings: dict[str, dict[str, int]] = {}
        self.docs: dict[str, Counter] = {}
        self.largos: dict[str, int] = {}
        self.orden: dict[str, int] = {}  # desempate: el mismo que la posición en el índice original
        self.total = 0

    def alta(self, ident: str, texto: str, orden: int) -> None:
        if ident in self.docs:
            self.baja(ident)
        d = Counter(lexico.tokenizar(texto))
        self.docs[ident], self.largos[ident], self.orden[ident] = d, sum(d.values()), orden
        self.total += self.largos[ident]
        for t, tf in d.items():
            self.postings.setdefault(t, {})[ident] = tf

    def baja(self, ident: str) -> None:
        d = self.docs.pop(ident)
        self.total -= self.largos.pop(ident)
        del self.orden[ident]
        for t in d:
            del self.postings[t][ident]
            if not self.postings[t]:
                del self.postings[t]

    def buscar(self, consulta: str, top_k: int, permitidos: set[str]) -> list[str]:
        n = len(self.docs)
        medio = self.total / max(n, 1)
        puntos: dict[str, float] = {}
        for t in lexico.tokenizar(consulta):
            lista = self.postings.get(t)
            if not lista:
                continue
            idf = math.log(1 + (n - len(lista) + 0.5) / (len(lista) + 0.5))
            for i, tf in lista.items():
                norm = tf + self.k1 * (1 - self.b + self.b * self.largos[i] / medio)
                puntos[i] = puntos.get(i, 0.0) + idf * tf * (self.k1 + 1) / norm
        res = [i for i, s in puntos.items() if s > 0 and i in permitidos]
        res.sort(key=lambda i: (-puntos[i], self.orden[i]))
        return res[:top_k]


def ms(desde: float) -> float:
    return (time.perf_counter() - desde) * 1000


def resumen(tiempos: list[float]) -> dict:
    return {"p50_ms": metricas.percentil(tiempos, 50), "p95_ms": metricas.percentil(tiempos, 95),
            "mediciones": len(tiempos)}


def repetir(f) -> dict:
    """Ejecuta `f` varias veces y resume lo que tarda."""
    tiempos = []
    for _ in range(ARRANQUES):
        t0 = time.perf_counter()
        f()
        tiempos.append(ms(t0))
    return {"p50_ms": metricas.percentil(tiempos, 50), "min_ms": min(tiempos), "max_ms": max(tiempos),
            "mediciones": len(tiempos)}


def consultas() -> list[tuple[str, str | None]]:
    """Las consultas de la actividad, con su marca las filtradas."""
    salida = []
    for f in ["consultas_desarrollo.csv", "consultas_evaluacion.csv"]:
        salida += [(q, None) for q in datos.leer_csv(f).query_text]
    filtradas = datos.leer_csv("consultas_filtradas.csv")
    return salida + list(zip(filtradas.query_text, filtradas.filter_value))


def permitidos_de(docs: dict, marca: str | None) -> set[str]:
    return {i for i, d in docs.items() if d.get("active") is True and (marca is None or d.get("brand") == marca)}


def medir(nombre_motor: str, representacion: str, repeticiones: int) -> dict:
    cfg = config.cargar()
    top_k, h = cfg["busqueda"]["top_k"], cfg["hibrido"]
    n, k = h["candidatos"], h["k_rrf"]
    coleccion = config.nombre_coleccion(PROVEEDOR, representacion)
    motor = motores.crear(nombre_motor)
    preguntas = consultas()
    vectores = embeddings.crear(PROVEEDOR).codificar([q for q, _ in preguntas], "consulta")
    casos = [(q, marca, v) for (q, marca), v in zip(preguntas, vectores)]

    # ------------------------------------------------------------ arranque
    documentos = motor.documentos(coleccion)
    leer = repetir(lambda: motor.documentos(coleccion))
    indice = IndiceLexico(documentos)
    construir = repetir(lambda: IndiceLexico(documentos))
    tracemalloc.start()
    copia = IndiceLexico(documentos)
    memoria_mb = tracemalloc.get_traced_memory()[0] / 1e6
    tracemalloc.stop()
    del copia

    q, marca, v = casos[0]

    def primera_consulta():  # un motor nuevo no tiene índice: lee la colección y lo construye
        motores.crear(nombre_motor).buscar_hibrido(coleccion, v, q, top_k, marca=marca, bm25="aplicacion")

    primera = repetir(primera_consulta)

    # ------------------------------------------------------------ índice en disco
    with tempfile.TemporaryDirectory() as carpeta:
        fichero = Path(carpeta) / "indice.pickle"
        guardar = repetir(lambda: fichero.write_bytes(pickle.dumps(indice, protocol=pickle.HIGHEST_PROTOCOL)))
        disco_mb = fichero.stat().st_size / 1e6
        cargar = repetir(lambda: pickle.loads(fichero.read_bytes()))
        cargado = pickle.loads(fichero.read_bytes())
    comprobar = repetir(lambda: motor.contar(coleccion))

    # ------------------------------------------------------------ filtros precalculados
    t0 = time.perf_counter()
    cache = {m: permitidos_de(indice.docs, m) for m in {None} | {marca for _, marca, _ in casos}}
    precalcular_ms = ms(t0)

    # ------------------------------------------------------------ índice incremental
    t0 = time.perf_counter()
    inc = BM25Incremental()
    ids = list(indice.docs)
    for pos, i in enumerate(ids):
        inc.alta(i, indice.docs[i].get("texto") or "", pos)
    construir_inc_ms = ms(t0)
    paso = max(len(ids) // ACTUALIZADOS, 1)
    tocados = list(range(0, len(ids), paso))[:ACTUALIZADOS]
    t0 = time.perf_counter()
    for pos in tocados:
        inc.baja(ids[pos])
    baja_ms = ms(t0) / len(tocados)
    resto = [i for p, i in enumerate(ids) if p not in set(tocados)]
    desde_cero = lexico.BM25(resto, [indice.docs[i].get("texto") or "" for i in resto])
    distintas_bajas = sum(
        inc.buscar(q, n, cache[marca]) != [i for i, _ in desde_cero.buscar(q, n, cache[marca])]
        for q, marca, _ in casos)
    t0 = time.perf_counter()
    for pos in tocados:
        inc.alta(ids[pos], indice.docs[ids[pos]].get("texto") or "", pos)
    alta_ms = ms(t0) / len(tocados)

    # ------------------------------------------------------------ consultas
    hilo = ThreadPoolExecutor(max_workers=1)
    fases = {f: [] for f in ("densa", "filtro", "bm25", "fusion")}

    def fusionar(densos, lexicos):
        return [i for i, _ in rrf([[r.record_id for r in densos], lexicos], k, top_k)]

    def actual(q, marca, v, anotar=False):
        t0 = time.perf_counter()
        densos = motor.buscar_vector(coleccion, v, n, marca=marca)
        t1 = time.perf_counter()
        permitidos = permitidos_de(indice.docs, marca)
        t2 = time.perf_counter()
        lexicos = [i for i, _ in indice.bm25.buscar(q, n, permitidos)]
        t3 = time.perf_counter()
        salida = fusionar(densos, lexicos)
        if anotar:
            for f, a, b in (("densa", t0, t1), ("filtro", t1, t2), ("bm25", t2, t3), ("fusion", t3, time.perf_counter())):
                fases[f].append((b - a) * 1000)
        return salida

    def precalculado(q, marca, v):
        densos = motor.buscar_vector(coleccion, v, n, marca=marca)
        return fusionar(densos, [i for i, _ in indice.bm25.buscar(q, n, cache[marca])])

    def paralelo(q, marca, v):
        futuro = hilo.submit(motor.buscar_vector, coleccion, v, n, marca=marca)
        lexicos = [i for i, _ in indice.bm25.buscar(q, n, permitidos_de(indice.docs, marca))]
        return fusionar(futuro.result(), lexicos)

    def combinado(q, marca, v):
        futuro = hilo.submit(motor.buscar_vector, coleccion, v, n, marca=marca)
        lexicos = [i for i, _ in indice.bm25.buscar(q, n, cache[marca])]
        return fusionar(futuro.result(), lexicos)

    def incremental(q, marca, v):
        densos = motor.buscar_vector(coleccion, v, n, marca=marca)
        return fusionar(densos, inc.buscar(q, n, permitidos_de(indice.docs, marca)))

    def todo(q, marca, v):
        futuro = hilo.submit(motor.buscar_vector, coleccion, v, n, marca=marca)
        lexicos = inc.buscar(q, n, cache[marca])
        return fusionar(futuro.result(), lexicos)

    def desde_disco(q, marca, v):
        densos = motor.buscar_vector(coleccion, v, n, marca=marca)
        return fusionar(densos, [i for i, _ in cargado.buscar(q, n, marca)])

    def densa(q, marca, v):
        return [r.record_id for r in motor.buscar_vector(coleccion, v, top_k, marca=marca)]

    variantes = {"densa": densa, "actual": actual, "disco": desde_disco, "filtros_precalculados": precalculado,
                 "paralelo": paralelo, "incremental": incremental, "paralelo_y_filtros": combinado,
                 "todo_combinado": todo}
    if "motor" in motor.modos_bm25():
        variantes["integrada"] = lambda q, marca, v: [
            r.record_id for r in motor.buscar_hibrido(coleccion, v, q, top_k, marca=marca, bm25="motor")]

    referencia = [actual(*c) for c in casos]
    de_la_app = [[r.record_id for r in motor.buscar_hibrido(coleccion, v, q, top_k, marca=m, bm25="aplicacion")]
                 for q, m, v in casos]
    assert referencia == de_la_app, "la variante «actual» no reproduce el ranking de la aplicación"
    ranking = {}
    for nombre, f in variantes.items():
        if nombre in ("densa", "actual"):
            continue
        ranking[nombre] = sum(f(*c) == r for c, r in zip(casos, referencia))

    tiempos = {nombre: [] for nombre in variantes}
    nombres = list(variantes)
    for r in range(repeticiones):
        orden = nombres[r % len(nombres):] + nombres[: r % len(nombres)]
        for c in casos:
            for nombre in orden:
                t0 = time.perf_counter()
                variantes[nombre](*c)
                tiempos[nombre].append(ms(t0))
        for c in casos:
            actual(*c, anotar=True)
    hilo.shutdown()

    return {
        "motor": nombre_motor, "representacion": representacion, "coleccion": coleccion,
        "documentos": len(indice), "consultas": len(casos), "repeticiones": repeticiones,
        "arranque": {"leer_documentos": leer, "construir_indice": construir,
                     "primera_consulta": primera, "memoria_indice_mb": memoria_mb},
        "disco": {"guardar": guardar, "cargar": cargar, "tamano_mb": disco_mb,
                  "comprobar_recuento": comprobar},
        "incremental": {"construir_ms": construir_inc_ms, "baja_por_documento_ms": baja_ms,
                        "alta_por_documento_ms": alta_ms, "consultas_distintas_tras_bajas": distintas_bajas,
                        "documentos_tocados": len(tocados)},
        "filtros_precalculados": {"precalcular_ms": precalcular_ms, "marcas": len(cache)},
        "fases_de_la_actual": {f: resumen(t) for f, t in fases.items()},
        "latencia": {nombre: resumen(t) for nombre, t in tiempos.items()},
        "consultas_con_el_mismo_ranking": ranking,
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--motores", nargs="+", default=["qdrant", "chroma"], choices=list(motores.MOTORES))
    p.add_argument("--representaciones", nargs="+", default=["titulo", "completo"], choices=["titulo", "completo"])
    p.add_argument("--repeticiones", type=int, default=20)
    p.add_argument("--salida", default="bm25_variantes.json")
    args = p.parse_args()
    destino = RAIZ / "resultados" / "experimentos" / args.salida
    res = json.loads(destino.read_text(encoding="utf-8")) if destino.exists() else {"medidas": []}
    res.update({"fecha": datetime.now().isoformat(timespec="seconds"), "sistema": platform.platform(),
                "procesador": platform.processor(), "proveedor": PROVEEDOR})
    for nombre_motor in args.motores:
        for representacion in args.representaciones:
            fila = medir(nombre_motor, representacion, args.repeticiones)
            res["medidas"] = [f for f in res["medidas"]
                              if (f["motor"], f["representacion"]) != (nombre_motor, representacion)] + [fila]
            destino.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
            print(f"{nombre_motor:7} {representacion:9} " + "  ".join(
                f"{v}={t['p50_ms']:.1f}" for v, t in fila["latencia"].items()), flush=True)
            a = fila["arranque"]
            print("        arranque p50: " + "  ".join(f"{k}={a[k]['p50_ms']:.0f}" for k in
                  ("leer_documentos", "construir_indice", "primera_consulta")) + "\n        mismo ranking: "
                  f"{fila['consultas_con_el_mismo_ranking']} de {fila['consultas']}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
