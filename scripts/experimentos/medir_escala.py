"""Experimento: cómo crecen los tiempos de la búsqueda híbrida con el tamaño del catálogo.

Para cada motor, tamaño y variante de texto crea una colección temporal (prefijo `aurum__escala__`),
mide y la borra:

- 1.500 productos: uno de cada diez del catálogo.
- 15.000: el catálogo.
- 150.000: el catálogo y 9 copias con identificadores nuevos y el vector perturbado, con dos
  variantes del texto de las copias:
    - "repetido": el mismo texto, así que el vocabulario del BM25 no crece;
    - "creciente": en cada copia se renombran palabras poco frecuentes para que el vocabulario
      crezca como predice la ley de Heaps ajustada sobre el catálogo real.
  Son datos artificiales: sirven para medir tiempos y la fidelidad del índice, no la relevancia.

Compara la híbrida con el BM25 en la aplicación sin optimizar, la mejor combinación de
medir_bm25.py (índice incremental, búsquedas en paralelo y filtros precalculados) y las híbridas
integradas del motor. Da la latencia de todas las consultas y, aparte, con filtro de marca y sin él.
Mide además el arranque, la memoria, el índice en disco, las actualizaciones de un documento y la
fidelidad del índice vectorial frente a la búsqueda exacta (recall@10).

    python scripts/experimentos/medir_escala.py --motores qdrant --tamanos 150000
        [--textos repetido creciente] [--repeticiones 10] [--pasada 1] [--salida escala.json]

Escribe en resultados/experimentos/. Guarda cada combinación al terminarla. No llama a la API: los
vectores salen de la caché. Para que la memoria máxima sea la de una combinación, conviene lanzar
una combinación por proceso.
"""

from __future__ import annotations

import argparse
import gc
import json
import math
import pickle
import platform
import re
import subprocess
import sys
import tempfile
import time
import tracemalloc
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from aurum import config, datos, embeddings, lexico, motores  # noqa: E402
from aurum.hibrido import IndiceLexico, rrf  # noqa: E402

import medir_bm25 as base  # noqa: E402  (mismo directorio)
from equipo import equipo  # noqa: E402  (mismo directorio)

PROVEEDOR, REPRESENTACION = "openai", "completo"
RUIDO = 0.01  # desviación típica del ruido que se suma a cada componente de los vectores copiados
ARRANQUES = 3
ESPERAS = 20  # veces que se vuelve a esperar a la indexación antes de rendirse
CONSULTAS_FIDELIDAD = 200  # la mitad sin filtro y la mitad con la marca del producto del que salen
PARECIDO = 1e-5  # margen para dar por empatados dos resultados al calcular la fidelidad
_PALABRA = re.compile(r"[^\W_]+")


# ------------------------------------------------------------------ memoria

def _windows():
    import ctypes
    from ctypes import wintypes

    return ctypes, wintypes, ctypes.WinDLL("kernel32")


def memoria_maxima_mb() -> float:
    """El mayor uso de memoria del proceso hasta ahora (Windows; en otros sistemas, 0)."""
    if sys.platform != "win32":
        return 0.0
    ctypes, wintypes, kernel = _windows()

    class Contadores(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("fallos", wintypes.DWORD)] + [
            (c, ctypes.c_size_t) for c in ("maximo", "actual", "c1", "c2", "c3", "c4", "c5", "c6")]

    contadores = Contadores()
    contadores.cb = ctypes.sizeof(contadores)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(contadores), contadores.cb)
    return contadores.maximo / 1e6


def memoria_libre_mb() -> float:
    if sys.platform != "win32":
        return 0.0
    ctypes, wintypes, kernel = _windows()

    class Estado(ctypes.Structure):
        _fields_ = [("longitud", wintypes.DWORD), ("carga", wintypes.DWORD)] + [
            (c, ctypes.c_ulonglong) for c in ("total", "libre", "c1", "c2", "c3", "c4", "c5")]

    estado = Estado()
    estado.longitud = ctypes.sizeof(estado)
    kernel.GlobalMemoryStatusEx(ctypes.byref(estado))
    return estado.libre / 1e6


def memoria_del_motor(nombre_motor: str) -> str | None:
    try:
        r = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", f"aurum-{nombre_motor}"],
                           capture_output=True, text=True, timeout=60)
        return r.stdout.strip() or None
    except Exception:
        return None


# ------------------------------------------------------------------ catálogo ampliado

def vocabulario_por_documento(textos) -> list[set[str]]:
    return [set(lexico.tokenizar(t)) for t in textos]


def ajustar_heaps(terminos: list[set[str]]) -> dict:
    """V = K · n^beta sobre muestras del catálogo real (ley de Heaps)."""
    azar = np.random.default_rng(1)
    orden = azar.permutation(len(terminos))
    tamanos, vocabularios, vistos, hechos = [1500, 3000, 7500, len(terminos)], [], set(), 0
    for n in tamanos:
        for i in orden[hechos:n]:
            vistos |= terminos[i]
        hechos = n
        vocabularios.append(len(vistos))
    beta, log_k = np.polyfit(np.log(tamanos), np.log(vocabularios), 1)
    return {"beta": float(beta), "k": float(math.exp(log_k)), "tamanos": tamanos, "vocabulario": vocabularios}


def renombrados(terminos: list[set[str]], copias: int, factor: float) -> list[set[str]]:
    """Para cada copia, las palabras poco frecuentes que se renombran en ella. Cada una añade una
    palabra al vocabulario: entre todas lo llevan a lo que predice Heaps."""
    df = Counter(t for d in terminos for t in d)
    nuevas = int(len(df) * (factor - 1) / copias)
    azar = np.random.default_rng(2)
    raros = sorted(t for t, f in df.items() if f <= 3)
    if len(raros) < nuevas:
        raros = sorted(df, key=lambda t: (df[t], t))[:nuevas]
    return [{raros[i] for i in azar.choice(len(raros), size=min(nuevas, len(raros)), replace=False)}
            for _ in range(copias)]


def renombrar(textos: list[str], palabras: set[str], sufijo: str) -> list[str]:
    cache: dict[str, str] = {}

    def cambiar(m):
        palabra = m.group(0)
        if palabra not in cache:
            t = lexico.tokenizar(palabra)
            cache[palabra] = palabra + sufijo if len(t) == 1 and t[0] in palabras else palabra
        return cache[palabra]

    return [_PALABRA.sub(cambiar, t) for t in textos]


def lotes(productos, textos, vectores, tamano: int, por_copia: list[set[str]] | None):
    """El catálogo de `tamano` productos, en trozos para no tenerlo entero en memoria."""
    n = len(productos)
    if tamano <= n:
        paso = n // tamano
        filas = list(range(0, n, paso))[:tamano]
        yield productos.iloc[filas].reset_index(drop=True), [textos[i] for i in filas], vectores[filas]
        return
    azar = np.random.default_rng(0)
    for k in range(tamano // n):
        if k == 0:
            yield productos, textos, vectores
            continue
        copia = productos.copy()
        copia["record_id"] = [str(uuid.uuid5(uuid.NAMESPACE_URL, f"{r}-{k}")) for r in productos.record_id]
        copia["product_id"] = [f"{p}-copia{k}" for p in productos.product_id]
        v = vectores + azar.normal(0, RUIDO, vectores.shape).astype(vectores.dtype)
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        t = textos if por_copia is None else renombrar(textos, por_copia[k - 1], f"q{k}")
        yield copia, t, v


class Oraculo:
    """Los 10 mejores exactos (coseno con todos los vectores) de cada consulta, calculados a la vez
    que se ingesta, sin guardar el catálogo ampliado en memoria."""

    def __init__(self, consultas: np.ndarray, marcas: list[str | None], top_k: int = 10):
        self.q = consultas / np.linalg.norm(consultas, axis=1, keepdims=True)
        self.marcas, self.top_k = marcas, top_k
        self.mejores = [np.empty(0, dtype=np.float32) for _ in marcas]

    def ver(self, productos, vectores: np.ndarray) -> None:
        v = vectores / np.linalg.norm(vectores, axis=1, keepdims=True)
        sim = v @ self.q.T
        marca = productos.brand.to_numpy()
        por_marca = {m: marca == m for m in set(self.marcas) if m is not None}
        for j, m in enumerate(self.marcas):
            s = sim[:, j] if m is None else sim[por_marca[m], j]
            todos = np.concatenate([self.mejores[j], s])
            self.mejores[j] = -np.sort(-todos)[: self.top_k]

    def fidelidad(self, motor, coleccion: str) -> dict:
        aciertos = {"sin_filtro": [], "con_filtro": []}
        for j, m in enumerate(self.marcas):
            exactos = self.mejores[j]
            if not len(exactos):
                continue
            r = motor.buscar_vector(coleccion, self.q[j], self.top_k, marca=m)
            buenos = sum(x.score >= exactos[-1] - PARECIDO for x in r)
            aciertos["sin_filtro" if m is None else "con_filtro"].append(min(buenos, len(exactos)) / len(exactos))
        return {nombre: {"recall_10": float(np.mean(a)), "consultas": len(a)} for nombre, a in aciertos.items() if a}


def consultas_de_fidelidad(productos, vectores) -> tuple[np.ndarray, list]:
    azar = np.random.default_rng(3)
    con_marca = np.flatnonzero(productos.brand.notna().to_numpy())
    filas = azar.choice(con_marca, size=CONSULTAS_FIDELIDAD, replace=False)
    q = vectores[filas] + azar.normal(0, RUIDO, (len(filas), vectores.shape[1])).astype(vectores.dtype)
    marcas = [None if i < CONSULTAS_FIDELIDAD // 2 else productos.brand.iloc[f] for i, f in enumerate(filas)]
    return q, marcas


def cargar(motor, coleccion: str, productos, textos, vectores, tamano: int, por_copia, oraculo) -> dict:
    motor.crear_coleccion(coleccion, vectores.shape[1], recrear=True)
    ingesta_s = 0.0
    for filas, t, v in lotes(productos, textos, vectores, tamano, por_copia):
        t0 = time.perf_counter()
        motor.ingestar(coleccion, filas, v, t)
        ingesta_s += time.perf_counter() - t0
        oraculo.ver(filas, v)
    t0 = time.perf_counter()
    for intento in range(ESPERAS):
        try:
            motor.esperar_indexacion(coleccion, esperados=tamano)
            break
        except Exception as e:  # el plazo de config.toml está pensado para 15.000
            if intento == ESPERAS - 1:
                raise
            print(f"        indexando todavía: {e}", flush=True)
            time.sleep(30)
    return {"ingesta_s": ingesta_s, "indexacion_s": time.perf_counter() - t0}


# ------------------------------------------------------------------ medición

def repetir(f) -> dict:
    base.ARRANQUES = ARRANQUES
    return base.repetir(f)


def cronometrar(variantes: dict, casos, repeticiones: int) -> dict:
    """Latencia de cada variante, turnando el orden; aparte, las consultas con filtro y sin él."""
    tiempos = {nombre: {"todas": [], "sin_filtro": [], "con_filtro": []} for nombre in variantes}
    nombres = list(variantes)
    for r in range(repeticiones):
        orden = nombres[r % len(nombres):] + nombres[: r % len(nombres)]
        for q, marca, v in casos:
            for nombre in orden:
                t0 = time.perf_counter()
                variantes[nombre](q, marca, v)
                t = base.ms(t0)
                tiempos[nombre]["todas"].append(t)
                tiempos[nombre]["sin_filtro" if marca is None else "con_filtro"].append(t)
    return {nombre: {g: base.resumen(t) for g, t in grupos.items() if t} for nombre, grupos in tiempos.items()}


def medir(nombre_motor: str, coleccion: str, tamano: int, casos, repeticiones: int) -> dict:
    cfg = config.cargar()
    top_k, h = cfg["busqueda"]["top_k"], cfg["hibrido"]
    n, k = h["candidatos"], h["k_rrf"]
    motor = motores.crear(nombre_motor)
    q, marca, v = casos[0]

    # ------------------------------------------------------------ arranque, memoria y disco
    documentos = motor.documentos(coleccion)
    assert len(documentos) == tamano, f"{len(documentos)} documentos, se esperaban {tamano}"
    leer = repetir(lambda: motor.documentos(coleccion))
    construir = repetir(lambda: IndiceLexico(documentos))
    primera = repetir(lambda: motores.crear(nombre_motor).buscar_hibrido(
        coleccion, v, q, top_k, marca=marca, bm25="aplicacion"))
    gc.collect()
    tracemalloc.start()
    indice = IndiceLexico(documentos)
    memoria_mb = tracemalloc.get_traced_memory()[0] / 1e6
    tracemalloc.stop()
    del documentos
    vocabulario = len(indice.bm25.idf)
    with tempfile.TemporaryDirectory() as carpeta:
        fichero = Path(carpeta) / "indice.pickle"
        guardar = repetir(lambda: fichero.write_bytes(pickle.dumps(indice, protocol=pickle.HIGHEST_PROTOCOL)))
        disco_mb = fichero.stat().st_size / 1e6
        del indice
        gc.collect()
        cargar_t = repetir(lambda: pickle.loads(fichero.read_bytes()))
        indice = pickle.loads(fichero.read_bytes())
    gc.collect()

    hilo = ThreadPoolExecutor(max_workers=1)

    def fusionar(densos, lexicos):
        return [i for i, _ in rrf([[r.record_id for r in densos], lexicos], k, top_k)]

    def densa(q, marca, v):
        return [r.record_id for r in motor.buscar_vector(coleccion, v, top_k, marca=marca)]

    def actual(q, marca, v):
        densos = motor.buscar_vector(coleccion, v, n, marca=marca)
        permitidos = base.permitidos_de(indice.docs, marca)
        return fusionar(densos, [i for i, _ in indice.bm25.buscar(q, n, permitidos)])

    def integrada(modo):
        return lambda q, marca, v: [
            r.record_id for r in motor.buscar_hibrido(coleccion, v, q, top_k, marca=marca, bm25=modo)]

    # ------------------------------------------------------------ consultas: sin optimizar e integradas
    variantes = {"densa": densa, "actual": actual}
    for modo in motor.bm25_motor:
        variantes["integrada" if modo == "motor" else f"integrada_{modo}"] = integrada(modo)
    for c in casos:  # calentamiento, sin cronometrar
        for f in variantes.values():
            f(*c)
    latencia = cronometrar(variantes, casos, repeticiones)
    referencia = [actual(*c) for c in casos]

    # ------------------------------------------------------------ índice incremental y filtros
    docs = indice.docs
    del indice, variantes
    gc.collect()
    ids = list(docs)
    t0 = time.perf_counter()
    inc = base.BM25Incremental()
    for pos, i in enumerate(ids):
        inc.alta(i, docs[i].get("texto") or "", pos)
    construir_inc_ms = base.ms(t0)
    tocados = list(range(0, len(ids), max(len(ids) // 100, 1)))[:100]
    t0 = time.perf_counter()
    for pos in tocados:
        inc.baja(ids[pos])
    baja_ms = base.ms(t0) / len(tocados)
    t0 = time.perf_counter()
    for pos in tocados:
        inc.alta(ids[pos], docs[ids[pos]].get("texto") or "", pos)
    alta_ms = base.ms(t0) / len(tocados)
    cache = {m: base.permitidos_de(docs, m) for m in {None} | {marca for _, marca, _ in casos}}

    def todo(q, marca, v):
        futuro = hilo.submit(motor.buscar_vector, coleccion, v, n, marca=marca)
        lexicos = inc.buscar(q, n, cache[marca])
        return fusionar(futuro.result(), lexicos)

    for c in casos:
        todo(*c)
    segunda = cronometrar({"densa_segunda_fase": densa, "todo_combinado": todo}, casos, repeticiones)
    iguales = sum(todo(*c) == r for c, r in zip(casos, referencia))
    hilo.shutdown()

    return {
        "vocabulario": vocabulario,
        "arranque": {"leer_documentos": leer, "construir_indice": construir,
                     "primera_consulta": primera, "memoria_indice_mb": memoria_mb},
        "disco": {"guardar": guardar, "cargar": cargar_t, "tamano_mb": disco_mb},
        "incremental": {"construir_ms": construir_inc_ms, "baja_por_documento_ms": baja_ms,
                        "alta_por_documento_ms": alta_ms},
        "latencia": {**latencia, **segunda},
        "consultas_con_el_mismo_ranking": iguales,
    }


def esperar_motor(nombre_motor: str):
    for intento in range(36):
        try:
            return motores.crear(nombre_motor)
        except Exception as e:  # el contenedor puede estar arrancando
            if intento == 35:
                raise
            print(f"        esperando a {nombre_motor}: {type(e).__name__}", flush=True)
            time.sleep(5)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--motores", nargs="+", default=list(motores.MOTORES), choices=list(motores.MOTORES))
    p.add_argument("--tamanos", nargs="+", type=int, default=[1500, 15000, 150000])
    p.add_argument("--textos", nargs="+", default=["repetido", "creciente"], choices=["repetido", "creciente"])
    p.add_argument("--repeticiones", type=int, default=10)
    p.add_argument("--pasada", type=int, default=1)
    p.add_argument("--salida", default="escala.json")
    args = p.parse_args()
    destino = RAIZ / "resultados" / "experimentos" / args.salida

    productos = datos.leer_catalogo(False)
    textos = [datos.texto_producto(f, REPRESENTACION) for f in productos.to_dict("records")]
    emb = embeddings.crear(PROVEEDOR)
    vectores = np.asarray(emb.codificar(textos, "documento"), dtype=np.float32)
    assert emb.llamadas_api == 0, "los vectores del catálogo no estaban en la caché"
    preguntas = base.consultas()
    consultas_v = emb.codificar([q for q, _ in preguntas], "consulta")
    casos = [(q, marca, v) for (q, marca), v in zip(preguntas, consultas_v)]
    q_fid, marcas_fid = consultas_de_fidelidad(productos, vectores)

    heaps, por_copia_por_tamano = None, {}
    for nombre_motor in args.motores:
        for tamano in args.tamanos:
            variantes = args.textos if tamano > len(productos) else ["repetido"]
            for variante in variantes:
                por_copia = None
                if variante == "creciente":
                    if tamano not in por_copia_por_tamano:
                        terminos = vocabulario_por_documento(textos)
                        heaps = ajustar_heaps(terminos)
                        copias = tamano // len(productos) - 1
                        factor = (tamano / len(productos)) ** heaps["beta"]
                        por_copia_por_tamano[tamano] = renombrados(terminos, copias, factor)
                        print(f"heaps: {heaps}", flush=True)
                    por_copia = por_copia_por_tamano[tamano]
                libre_antes = memoria_libre_mb()
                motor = esperar_motor(nombre_motor)
                coleccion = f"aurum__escala__{tamano}"  # los motores solo gestionan colecciones aurum__
                oraculo = Oraculo(q_fid, marcas_fid)
                try:
                    carga = cargar(motor, coleccion, productos, textos, vectores, tamano, por_copia, oraculo)
                    print(f"{nombre_motor:10} {tamano:7} {variante:9} carga: {carga}", flush=True)
                    fidelidad = oraculo.fidelidad(motor, coleccion)
                    print(f"        fidelidad: {fidelidad}", flush=True)
                    memoria_motor = memoria_del_motor(nombre_motor)
                    fila = {"motor": nombre_motor, "documentos": tamano, "texto": variante, "pasada": args.pasada,
                            "consultas": len(casos), "repeticiones": args.repeticiones, "carga": carga,
                            "fidelidad": fidelidad, "memoria_del_motor": memoria_motor,
                            **medir(nombre_motor, coleccion, tamano, casos, args.repeticiones)}
                    fila["memoria_maxima_del_proceso_mb"] = memoria_maxima_mb()
                    fila["memoria_libre_antes_mb"] = libre_antes
                    fila["memoria_libre_despues_mb"] = memoria_libre_mb()
                finally:
                    if motor.existe(coleccion):
                        motor.borrar_coleccion(coleccion)
                res = json.loads(destino.read_text(encoding="utf-8")) if destino.exists() else {"medidas": []}
                res.update({"fecha": datetime.now().isoformat(timespec="seconds"), "sistema": platform.platform(),
                            "procesador": platform.processor(), "equipo": equipo(), "proveedor": PROVEEDOR,
                            "representacion": REPRESENTACION, "ruido_de_las_copias": RUIDO})
                if heaps:
                    res["heaps"] = heaps
                clave = ("motor", "documentos", "texto", "pasada")
                res["medidas"] = [f for f in res["medidas"] if [f[c] for c in clave] != [fila[c] for c in clave]] + [fila]
                destino.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
                a = fila["arranque"]
                print("        " + "  ".join(f"{x}={t['todas']['p50_ms']:.1f}" for x, t in fila["latencia"].items())
                      + f"  | leer={a['leer_documentos']['p50_ms']:.0f} construir={a['construir_indice']['p50_ms']:.0f}"
                      + f" cargar={fila['disco']['cargar']['p50_ms']:.0f} memoria={a['memoria_indice_mb']:.0f}MB"
                      + f" proceso={fila['memoria_maxima_del_proceso_mb']:.0f}MB libre={libre_antes:.0f}MB"
                      + f" vocabulario={fila['vocabulario']}"
                      + f" | mismo ranking {fila['consultas_con_el_mismo_ranking']} de {len(casos)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
