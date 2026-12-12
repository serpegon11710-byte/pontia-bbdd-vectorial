"""Reordenación con cross-encoder (entrega 10).

Un cross-encoder puntúa el par (consulta, texto del producto) leyendo los dos textos juntos. Es más
preciso que comparar dos vectores, pero demasiado caro para todo el catálogo: solo reordena los N
primeros candidatos de una búsqueda (la primera etapa: densa o híbrida).

El texto de cada candidato es el de la representación de la colección, el mismo que se guarda en el
motor para el BM25 (`texto`). El modelo se carga una vez por proceso y se ejecuta en local (CPU).
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import replace
from functools import lru_cache

from aurum import config, datos, embeddings, metricas, motores
from aurum.busqueda import Resultado

log = logging.getLogger(__name__)
SEGUNDOS_CARGA: dict[str, float] = {}


@lru_cache(maxsize=None)
def cargar(modelo: str):
    """CrossEncoder de sentence-transformers; la primera vez lo descarga a la caché de Hugging Face."""
    from sentence_transformers import CrossEncoder

    t0 = time.perf_counter()
    ce = CrossEncoder(modelo, max_length=config.cargar()["reordenacion"]["max_longitud"], device="cpu")
    SEGUNDOS_CARGA[modelo] = time.perf_counter() - t0
    log.info("Cross-encoder %s cargado en %.1f s", modelo, SEGUNDOS_CARGA[modelo])
    return ce


def puntuar(modelo: str, consulta: str, textos: list[str], memo: dict | None = None) -> list[float]:
    """Puntuación de cada par (consulta, texto). Con `memo`, los pares ya puntuados no se recalculan:
    la evaluación lo usa porque los mismos candidatos aparecen en varias búsquedas y tamaños de lista.
    La latencia se mide sin `memo`."""
    if not textos:
        return []
    if memo is None:
        return [float(s) for s in cargar(modelo).predict([(consulta, t) for t in textos], batch_size=32, show_progress_bar=False)]
    nuevos = list(dict.fromkeys(t for t in textos if (modelo, consulta, t) not in memo))
    if nuevos:
        t0 = time.perf_counter()
        for t, s in zip(nuevos, puntuar(modelo, consulta, nuevos)):
            memo[(modelo, consulta, t)] = s
        log.debug("%s: %d pares nuevos en %.1f s", modelo, len(nuevos), time.perf_counter() - t0)
    return [memo[(modelo, consulta, t)] for t in textos]


def reordenar(
    motor: motores.Motor,
    coleccion: str,
    consulta: str,
    candidatos: list[Resultado],
    top_k: int,
    modelo: str | None = None,
    memo: dict | None = None,
) -> list[Resultado]:
    """Reordena los candidatos por la puntuación del cross-encoder y devuelve los top_k.

    El score de cada resultado pasa a ser la puntuación del cross-encoder (más alto = más relevante);
    no es un coseno ni una puntuación RRF. Un candidato sin texto en la colección se puntúa por su título.
    """
    modelo = modelo or config.cargar()["reordenacion"]["modelo"]
    textos = motor.textos(coleccion, [r.record_id for r in candidatos])
    pares = [textos.get(r.record_id) or r.title or "" for r in candidatos]
    puntos = puntuar(modelo, consulta, pares, memo)
    orden = sorted(zip(candidatos, puntos), key=lambda x: -x[1])[:top_k]
    return [replace(r, posicion=i, score=s) for i, (r, s) in enumerate(orden, start=1)]


def primera_etapa(motor: motores.Motor, coleccion: str, vector, consulta: str, n: int, modo: str, bm25: str | None, marca: str | None = None) -> list[Resultado]:
    """Los n primeros candidatos de la búsqueda de base (densa o híbrida)."""
    if modo == "densa":
        return motor.buscar_vector(coleccion, vector, n, marca=marca)
    return motor.buscar_hibrido(coleccion, vector, consulta, n, marca=marca, bm25=bm25)


# --------------------------------------------------------------------------- orden `reordenar`


def _frente_a_la_base(base: dict, otro: dict) -> dict:
    dif = [otro["por_consulta"][q]["ndcg_at_10"] - base["por_consulta"][q]["ndcg_at_10"] for q in base["por_consulta"]]
    return {
        "consultas_que_mejoran": sum(d > 1e-9 for d in dif),
        "consultas_que_empeoran": sum(d < -1e-9 for d in dif),
        "consultas_iguales": sum(abs(d) <= 1e-9 for d in dif),
    }


def orden_reordenar(args) -> int:
    """Calidad y latencia de la reordenación sobre cada búsqueda de base del motor, con cada modelo."""
    import pandas as pd

    from aurum import ordenes  # funciones comunes de evaluación (evita la importación circular)

    motor = motores.crear(args.motor)
    consultas = datos.leer_csv("consultas_desarrollo.csv")
    rels = ordenes._relevancias()
    cfg = config.cargar()
    top_k, r_cfg = cfg["busqueda"]["top_k"], cfg["reordenacion"]
    modelos = args.modelos or r_cfg["comparados"]
    barrido = sorted(set(r_cfg["barrido_candidatos"]) | {r_cfg["candidatos"]})
    n_max = max(barrido)
    emb = embeddings.crear(args.proveedor)
    variantes = [v for v in motor.variantes_busqueda() if not args.busquedas or v[0] in args.busquedas]
    densa = motor.variantes_busqueda()[0][0]
    memo: dict = {}  # puntuaciones ya calculadas, compartidas entre búsquedas y tamaños de lista
    rutas = []

    for rep in args.representaciones:
        nombre = config.nombre_coleccion(args.proveedor, rep, args.muestra)
        ruta = ordenes.EXPERIMENTOS / f"reordenacion__{ordenes._etiqueta(motor.nombre, nombre)}.json"
        rutas.append(ruta)
        configuracion = {
            "motor": motor.nombre,
            "proveedor": args.proveedor,
            "modelo_embeddings": emb.modelo,
            "representacion": rep,
            "coleccion": nombre,
            "candidatos": r_cfg["candidatos"],
            "barrido_candidatos": barrido,
            "max_longitud": r_cfg["max_longitud"],
            "texto_reordenado": "el de la representación de la colección (campo texto del motor)",
        }
        # Cada ejecución puede cubrir solo algunos modelos o búsquedas (--modelos, --busquedas): lo que
        # ya esté en el JSON de la misma configuración se conserva y se completa con lo nuevo.
        salida = _leer_previo(ruta, configuracion)
        medias, por_consulta, frente = salida["media"], salida["por_consulta"], salida["frente_a_la_base"]
        barridos, latencias = salida["barrido_candidatos"], salida["latencia_ms"]["reordenacion"]
        vec = emb.codificar(list(consultas.query_text), "consulta")
        cons = list(zip(consultas.to_dict("records"), vec))

        for etiqueta, modo, bm25 in variantes:
            cand = {c["query_id"]: primera_etapa(motor, nombre, v, c["query_text"], n_max, modo, bm25) for c, v in cons}
            base = ordenes._medir({q: [r.product_id for r in rs[:top_k]] for q, rs in cand.items()}, consultas, rels)
            medias.setdefault(etiqueta, {})["base"] = base["media"]
            pc = por_consulta.setdefault(etiqueta, {})
            for q in cand:
                pc.setdefault(q, {}).update({"consulta": base["por_consulta"][q]["consulta"], "ndcg_base": base["por_consulta"][q]["ndcg_at_10"]})
            for d in (frente, barridos, latencias):
                d.setdefault(etiqueta, {})

            for modelo in modelos:
                t_modelo = time.perf_counter()
                cargar(modelo)  # la carga no entra en la latencia: se mide aparte
                por_n = {}
                for n in barrido:
                    por_n[n] = {
                        c["query_id"]: [r.product_id for r in reordenar(motor, nombre, c["query_text"], cand[c["query_id"]][:n], top_k, modelo, memo)]
                        for c, _ in cons
                    }
                res = ordenes._medir(por_n[r_cfg["candidatos"]], consultas, rels)
                medias[etiqueta][modelo] = res["media"]
                frente[etiqueta][modelo] = _frente_a_la_base(base, res)
                barridos[etiqueta][modelo] = [{"candidatos": n, **ordenes._medir(f, consultas, rels)["media"]} for n, f in por_n.items()]
                for q in cand:
                    pc[q][f"ndcg_{modelo}"] = res["por_consulta"][q]["ndcg_at_10"]

                # Latencia de la reordenación sola (candidatos ya recuperados, modelo cargado, sin memo).
                # Depende del modelo y del número y la longitud de los textos, no de la búsqueda de base:
                # se mide solo sobre la primera (la densa) para no multiplicar el tiempo de CPU.
                if etiqueta == densa and args.repeticiones_latencia > 0:  # 0: solo calidad
                    t = []
                    for _ in range(args.repeticiones_latencia):
                        for c, _ in cons:
                            t0 = time.perf_counter()
                            reordenar(motor, nombre, c["query_text"], cand[c["query_id"]][: r_cfg["candidatos"]], top_k, modelo)
                            t.append((time.perf_counter() - t0) * 1000)
                    latencias[etiqueta][modelo] = {"p50": metricas.percentil(t, 50), "p95": metricas.percentil(t, 95), "mediciones": len(t)}

                if modelo in SEGUNDOS_CARGA:
                    salida["latencia_ms"]["carga_modelo_s"][modelo] = round(SEGUNDOS_CARGA[modelo], 1)
                salida["configuracion"]["modelos_reordenacion"] = sorted({m for e in medias.values() for m in e if m != "base"})
                salida["entorno"] = ordenes._entorno(motor)
                ordenes._guardar_json(ruta, salida)  # se guarda tras cada modelo: un corte no pierde lo hecho
                log.info("%s · %s · %s: hecho en %.1f min", rep, etiqueta, modelo, (time.perf_counter() - t_modelo) / 60)

    filas = []
    for ruta in rutas:
        s = json.loads(ruta.read_text(encoding="utf-8"))
        c = s["configuracion"]
        for etiqueta, por_sistema in s["media"].items():
            for sistema, m in sorted(por_sistema.items(), key=lambda x: x[0] == "base"):
                filas.append({"motor": c["motor"], "proveedor": c["proveedor"], "representacion": c["representacion"], "busqueda": etiqueta, "sistema": sistema, **m})
    sufijo = "__muestra" if args.muestra else ""
    ordenes._guardar_json(ordenes.EXPERIMENTOS / f"comparativa_reordenacion__{ordenes._prefijo_motor(motor.nombre)}{args.proveedor}{sufijo}.json", filas)
    tabla = pd.DataFrame(filas)[["representacion", "busqueda", "sistema", "ndcg_at_10", "recall_at_10", "mrr_at_10"]]
    print("\n" + tabla.to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    return 0


_CLAVES_COMPATIBLES = ("motor", "proveedor", "modelo_embeddings", "representacion", "coleccion", "candidatos", "barrido_candidatos", "max_longitud")


def _leer_previo(ruta, configuracion: dict) -> dict:
    """El JSON de una ejecución anterior con la misma configuración, o uno vacío.

    Si la configuración cambió (otra colección, otro número de candidatos, otra longitud máxima), los
    resultados anteriores no son comparables y se descartan."""
    vacio = {
        "configuracion": {**configuracion, "modelos_reordenacion": []},
        "media": {},
        "frente_a_la_base": {},
        "barrido_candidatos": {},
        "por_consulta": {},
        "latencia_ms": {
            "reordenacion": {},
            "carga_modelo_s": {},
            "que_mide": "solo la reordenación de los candidatos ya recuperados, con el modelo cargado; sin la primera etapa ni el embedding de la consulta; medida sobre los candidatos de la búsqueda densa",
        },
        "entorno": {},
    }
    if not ruta.exists():
        return vacio
    previo = json.loads(ruta.read_text(encoding="utf-8"))
    if any(previo.get("configuracion", {}).get(k) != configuracion[k] for k in _CLAVES_COMPATIBLES):
        log.warning("%s tiene otra configuración: se descarta", ruta.name)
        return vacio
    previo["configuracion"].update(configuracion)
    return previo
