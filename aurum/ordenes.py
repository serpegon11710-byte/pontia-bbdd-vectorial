"""Implementación de las órdenes de la línea de órdenes (ver aurum/__main__.py)."""

from __future__ import annotations

import json
import logging
import platform
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from aurum import config, datos, embeddings, lexico, metricas, motores

log = logging.getLogger("aurum")

RESULTADOS = config.ruta("resultados")
EXPERIMENTOS = RESULTADOS / "experimentos"


def _prefijo_motor(motor: str) -> str:
    """Los resultados de Qdrant conservan los nombres de las entregas 1 a 3; los de otro motor llevan su nombre delante."""
    return "" if motor == "qdrant" else f"{motor}__"


def _etiqueta(motor: str, coleccion: str) -> str:
    """Nombre de los ficheros de experimentos de una colección: aurum__openai__completo o chroma__aurum__openai__completo."""
    return _prefijo_motor(motor) + coleccion


def _dir_config(motor: str, proveedor: str, rep: str, muestra: bool) -> Path:
    """Carpeta de resultados de una configuración: resultados/[<motor>__]<proveedor>__<representacion>[__muestra]/."""
    d = RESULTADOS / f"{_prefijo_motor(motor)}{proveedor}__{rep}{'__muestra' if muestra else ''}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _es_oficial(motor: str, proveedor: str, rep: str, muestra: bool) -> bool:
    """La configuración elegida en config.toml publica además sus ficheros en la raíz de resultados/."""
    cfg = config.cargar()
    return (
        not muestra
        and motor == cfg["motor"]["por_defecto"]
        and proveedor == cfg["embeddings"]["proveedor"]
        and rep == cfg["representacion"]["final"]
    )


def _publicar(origen: Path, nombres: list[str]) -> None:
    import shutil

    for n in nombres:
        shutil.copyfile(origen / n, RESULTADOS / n)
        log.info("Publicado resultados/%s (configuración oficial %s)", n, origen.name)


def _guardar_json(ruta: Path, contenido) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(contenido, ensure_ascii=False, indent=2, default=str), encoding="utf-8", newline="\n")
    log.info("Escrito %s", ruta.relative_to(config.RAIZ))


def _entorno(motor: motores.Motor) -> dict:
    return {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "sistema": platform.platform(),
        "procesador": platform.processor(),
        **motor.entorno(),
    }


# --------------------------------------------------------------------------- ingesta


def ingestar(args) -> int:
    motor = motores.crear(args.motor)
    productos = datos.leer_catalogo(args.muestra)
    emb = embeddings.crear(args.proveedor)
    for rep in args.representaciones:
        nombre = config.nombre_coleccion(args.proveedor, rep, args.muestra)
        textos = [datos.texto_producto(f, rep) for f in productos.to_dict("records")]
        emb.llamadas_api = emb.textos_calculados = 0  # contadores por representación
        t0 = time.perf_counter()
        vectores = emb.codificar(textos, "documento")
        t_emb = time.perf_counter() - t0
        t0 = time.perf_counter()
        motor.crear_coleccion(nombre, emb.dimension, recrear=args.recrear)
        t_col = time.perf_counter() - t0
        t0 = time.perf_counter()
        # El texto codificado se guarda también en el motor: lo puntúa el BM25 de la búsqueda híbrida.
        motor.ingestar(nombre, productos, vectores, textos)
        t_ing = time.perf_counter() - t0
        t0 = time.perf_counter()
        estado = motor.esperar_indexacion(nombre, esperados=len(productos))
        t_idx = time.perf_counter() - t0
        _guardar_json(
            EXPERIMENTOS / f"ingesta__{_etiqueta(motor.nombre, nombre)}.json",
            {
                "coleccion": nombre,
                "motor": motor.nombre,
                "proveedor": args.proveedor,
                "modelo": emb.modelo,
                "dimension": emb.dimension,
                "representacion": rep,
                "productos": len(productos),
                "textos_calculados_en_esta_ejecucion": emb.textos_calculados,
                "llamadas_api": emb.llamadas_api,
                "segundos_embeddings": round(t_emb, 1),
                "segundos_crear_coleccion": round(t_col, 1),
                "segundos_ingesta": round(t_ing, 1),
                "segundos_indexacion": round(t_idx, 1),
                "estado_final": estado,
                "entorno": _entorno(motor),
            },
        )
    return 0


# --------------------------------------------------------------------------- evaluación


def _relevancias() -> dict[str, dict[str, int]]:
    rel = datos.leer_csv("relevancias_desarrollo.csv")
    res: dict[str, dict[str, int]] = {}
    for f in rel.to_dict("records"):
        res.setdefault(f["query_id"], {})[f["product_id"]] = int(f["relevance"])
    return res


def _medir(recuperados: dict[str, list[str]], consultas: pd.DataFrame, rels: dict) -> dict:
    por_consulta = {}
    for c in consultas.to_dict("records"):
        r = rels.get(c["query_id"], {})
        ids = recuperados[c["query_id"]]
        por_consulta[c["query_id"]] = {
            "consulta": c["query_text"],
            "ndcg_at_10": metricas.ndcg_at_k(ids, r),
            "recall_at_10": metricas.recall_at_k(ids, r),
            "mrr_at_10": metricas.mrr_at_k(ids, r),
            "juzgados_en_top10": metricas.juzgados_en_top(ids, r),
            "recuperados": ids,
        }
    media = {
        m: float(np.mean([v[m] for v in por_consulta.values()]))
        for m in ["ndcg_at_10", "recall_at_10", "mrr_at_10", "juzgados_en_top10"]
    }
    return {"media": media, "por_consulta": por_consulta}


def evaluar(args) -> int:
    motor = motores.crear(args.motor)
    productos = datos.leer_catalogo(args.muestra)
    consultas = datos.leer_csv("consultas_desarrollo.csv")
    evaluacion = datos.leer_csv("consultas_evaluacion.csv")
    filtradas = datos.leer_csv("consultas_filtradas.csv")
    rels = _relevancias()
    top_k = config.cargar()["busqueda"]["top_k"]
    emb = embeddings.crear(args.proveedor)
    comparativa = []
    metricas_config: dict[str, dict] = {}

    for rep in args.representaciones:
        # Baseline léxico BM25 sobre el mismo texto.
        textos = [datos.texto_producto(f, rep) for f in productos.to_dict("records")]
        bm25 = lexico.BM25(productos.product_id.tolist(), textos)
        rec_bm25 = {c["query_id"]: [p for p, _ in bm25.buscar(c["query_text"], top_k)] for c in consultas.to_dict("records")}
        res_bm25 = _medir(rec_bm25, consultas, rels)
        res_bm25["configuracion"] = {"sistema": "bm25", "representacion": rep}
        _guardar_json(EXPERIMENTOS / f"evaluacion__bm25__{rep}{'__muestra' if args.muestra else ''}.json", res_bm25)
        # BM25 no depende del motor: entra en la comparativa una sola vez, con el motor por defecto.
        if motor.nombre == config.cargar()["motor"]["por_defecto"]:
            comparativa.append({"sistema": f"BM25 · {rep}", **res_bm25["media"]})

        # Sistema denso en el motor.
        nombre = config.nombre_coleccion(args.proveedor, rep, args.muestra)
        todas = list(consultas.query_text) + list(evaluacion.query_text) + list(filtradas.query_text)
        vec = emb.codificar(todas, "consulta")
        vec_dev = dict(zip(consultas.query_id, vec[: len(consultas)]))

        rec_ann = {}
        for qid, v in vec_dev.items():
            rec_ann[qid] = [r.product_id for r in motor.buscar_vector(nombre, v, top_k)]
        res = _medir(rec_ann, consultas, rels)

        # Fidelidad ANN: solapamiento del top-k HNSW con el oráculo exacto (todas las consultas).
        solapes = []
        for i, v in enumerate(vec):
            marca = filtradas.filter_value.iloc[i - len(consultas) - len(evaluacion)] if i >= len(consultas) + len(evaluacion) else None
            ann = [r.product_id for r in motor.buscar_vector(nombre, v, top_k, marca=marca)]
            exa = [r.product_id for r in motor.buscar_vector(nombre, v, top_k, marca=marca, exacto=True)]
            solapes.append(len(set(ann) & set(exa)) / max(len(exa), 1))

        # Latencia de la búsqueda en el motor (vector ya calculado): calentamiento y repeticiones.
        calentamiento, repeticiones = 5, 20
        for v in vec[:calentamiento]:
            motor.buscar_vector(nombre, v, top_k)
        tiempos = []
        for _ in range(repeticiones):
            for v in vec:
                t0 = time.perf_counter()
                motor.buscar_vector(nombre, v, top_k)
                tiempos.append((time.perf_counter() - t0) * 1000)

        res["fidelidad_ann"] = {
            "consultas": len(solapes),
            "solape_medio_top10": float(np.mean(solapes)),
            "solape_minimo_top10": float(np.min(solapes)),
            "hnsw": motor.parametros_indice(),
        }
        res["latencia"] = {
            "p50_ms": metricas.percentil(tiempos, 50),
            "p95_ms": metricas.percentil(tiempos, 95),
            "mediciones": len(tiempos),
            "calentamiento": calentamiento,
            "repeticiones_por_consulta": repeticiones,
            "que_mide": motor.que_mide_latencia,
        }
        res["configuracion"] = {
            "sistema": "denso",
            "motor": motor.nombre,
            "proveedor": args.proveedor,
            "modelo": emb.modelo,
            "dimension": emb.dimension,
            "representacion": rep,
            "coleccion": nombre,
            "distancia": motor.parametros_indice()["distancia"],
        }
        res["entorno"] = _entorno(motor)
        _guardar_json(EXPERIMENTOS / f"evaluacion__{_etiqueta(motor.nombre, nombre)}.json", res)
        comparativa.append(
            {
                "sistema": f"{'' if motor.nombre == 'qdrant' else motor.nombre.capitalize() + ' · '}{args.proveedor} · {rep}",
                "motor": motor.nombre,
                **res["media"],
                "fidelidad_ann": res["fidelidad_ann"]["solape_medio_top10"],
                "p50_ms": res["latencia"]["p50_ms"],
                "p95_ms": res["latencia"]["p95_ms"],
            }
        )

        # Búsqueda final: si config.toml elige la híbrida, las métricas principales son las suyas
        # (con su latencia completa, vector ya calculado) y las del denso quedan como referencia.
        elegida = _busqueda_configurada()
        principal = {**res["media"], "latencia": res["latencia"]}
        bm25_final = elegida.split("-", 1)[1] if elegida != "densa" else None
        if bm25_final and bm25_final in motor.modos_bm25():
            textos_dev = dict(zip(consultas.query_id, consultas.query_text))
            rec_final = {q: [r.product_id for r in motor.buscar_hibrido(nombre, v, textos_dev[q], top_k, bm25=bm25_final)] for q, v in vec_dev.items()}
            t_final = []
            for _ in range(repeticiones):
                for q, v in vec_dev.items():
                    t0 = time.perf_counter()
                    motor.buscar_hibrido(nombre, v, textos_dev[q], top_k, bm25=bm25_final)
                    t_final.append((time.perf_counter() - t0) * 1000)
            lat_final = {
                "p50_ms": metricas.percentil(t_final, 50),
                "p95_ms": metricas.percentil(t_final, 95),
                "mediciones": len(t_final),
                "que_mide": f"búsqueda {elegida} completa con el vector de la consulta ya calculado",
            }
            principal = {**_medir(rec_final, consultas, rels)["media"], "latencia": lat_final}
        elif bm25_final:
            elegida = "densa"  # el motor no tiene la híbrida integrada: sus métricas son las del denso

        metricas_config[rep] = {
            "busqueda": elegida,
            "ndcg_at_10": principal["ndcg_at_10"],
            "recall_at_10": principal["recall_at_10"],
            "mrr_at_10": principal["mrr_at_10"],
            "latency_p50_ms": principal["latencia"]["p50_ms"],
            "latency_p95_ms": principal["latencia"]["p95_ms"],
            "denso": {**res["media"], "latencia": res["latencia"]},
            "relevantes_para_recall_y_mrr": "E y S (relevancia >= 2)",
            "mapeo_ndcg": {"E": 3, "S": 2, "C": 1, "I": 0},
            "fidelidad_ann": res["fidelidad_ann"],
            "latencia": res["latencia"],
            "configuracion": res["configuracion"],
            "baseline_bm25": res_bm25["media"],
            "entorno": res["entorno"],
        }

    tabla = pd.DataFrame(comparativa)
    sufijo = "__muestra" if args.muestra else ""
    _guardar_json(EXPERIMENTOS / f"comparativa__{_prefijo_motor(motor.nombre)}{args.proveedor}{sufijo}.json", comparativa)

    # La comparativa de todas las configuraciones evaluadas (todos los proveedores) acompaña a cada metricas_desarrollo.json.
    comparativa_global = []
    for f in sorted(EXPERIMENTOS.glob(f"comparativa__*{sufijo}.json")):
        if args.muestra or not f.stem.endswith("__muestra"):
            comparativa_global += json.loads(f.read_text(encoding="utf-8"))
    for rep, m in metricas_config.items():
        destino = _dir_config(motor.nombre, args.proveedor, rep, args.muestra)
        _guardar_json(destino / "metricas_desarrollo.json", {**m, "comparativa": comparativa_global})
        if _es_oficial(motor.nombre, args.proveedor, rep, args.muestra):
            _publicar(destino, ["metricas_desarrollo.json"])
    print("\n" + tabla.to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    return 0


# --------------------------------------------------------------------------- búsqueda híbrida


def _frente_al_denso(res: dict, sistema: str) -> dict:
    dif = [res[sistema]["por_consulta"][q]["ndcg_at_10"] - res["denso"]["por_consulta"][q]["ndcg_at_10"] for q in res["denso"]["por_consulta"]]
    return {
        "consultas_que_mejoran": sum(d > 1e-9 for d in dif),
        "consultas_que_empeoran": sum(d < -1e-9 for d in dif),
        "consultas_iguales": sum(abs(d) <= 1e-9 for d in dif),
    }


def hibrido(args) -> int:
    """Entregas 6 y 8: BM25, denso e híbrido (RRF) con las mismas consultas, candidatos y métricas.

    Desde la entrega 8 el BM25 se calcula sobre el estado actual de la colección, no sobre el CSV:
    - bm25 / hibrido: BM25 y fusión en la aplicación (todos los motores).
    - bm25_motor / hibrido_motor: BM25 y fusión dentro del motor (Qdrant; PostgreSQL con pg_search).
    - bm25_tsvector / hibrido_tsvector: búsqueda de texto de PostgreSQL y fusión en SQL (solo PostgreSQL).
    Se evalúa sobre el catálogo inicial (antes de los eventos), que es el que tiene juicios.
    """
    motor = motores.crear(args.motor)
    consultas = datos.leer_csv("consultas_desarrollo.csv")
    rels = _relevancias()
    cfg = config.cargar()
    top_k, h = cfg["busqueda"]["top_k"], cfg["hibrido"]
    emb = embeddings.crear(args.proveedor)
    modos_bm25 = motor.modos_bm25()
    sufijo_modo = {m: "" if m == "aplicacion" else f"_{m}" for m in modos_bm25}
    filas = []

    for rep in args.representaciones:
        nombre = config.nombre_coleccion(args.proveedor, rep, args.muestra)
        vec = emb.codificar(list(consultas.query_text), "consulta")
        cons = list(zip(consultas.to_dict("records"), vec))

        # Índice BM25 de la aplicación: se construye una vez, leyendo la colección (se mide aparte).
        t0 = time.perf_counter()
        indice = motor.indice_lexico(nombre)
        construccion_s = time.perf_counter() - t0

        den = {c["query_id"]: [r.product_id for r in motor.buscar_vector(nombre, v, h["candidatos"])] for c, v in cons}
        res = {"denso": _medir({q: v[:top_k] for q, v in den.items()}, consultas, rels)}
        lex, barridos = {}, {}
        for modo in modos_bm25:
            s = sufijo_modo[modo]
            lex[modo] = {c["query_id"]: motor.buscar_bm25(nombre, c["query_text"], h["candidatos"], bm25=modo) for c, _ in cons}
            res[f"bm25{s}"] = _medir({q: v[:top_k] for q, v in lex[modo].items()}, consultas, rels)
            fusion = {}
            for kk in sorted(set(h["barrido_k"]) | {h["k_rrf"]}):
                fusion[kk] = {
                    c["query_id"]: [r.product_id for r in motor.buscar_hibrido(nombre, v, c["query_text"], top_k, bm25=modo, k_rrf=kk)]
                    for c, v in cons
                }
            res[f"hibrido{s}"] = _medir(fusion[h["k_rrf"]], consultas, rels)
            barridos[modo] = [{"k_rrf": kk, **_medir(f, consultas, rels)["media"]} for kk, f in fusion.items()]

        # Consulta a consulta: dónde cada sistema gana o pierde frente al denso.
        por_consulta = {}
        for q in den:
            por_consulta[q] = {
                "consulta": res["denso"]["por_consulta"][q]["consulta"],
                **{f"ndcg_{s}": r["por_consulta"][q]["ndcg_at_10"] for s, r in res.items()},
                **{f"solape_denso_bm25{sufijo_modo[m]}_top10": len(set(den[q][:top_k]) & set(lex[m][q][:top_k])) for m in modos_bm25},
            }

        # Latencia de la consulta híbrida completa con el vector ya calculado (sin el embedding).
        latencia = {}
        for modo in modos_bm25:
            for c, v in cons[:3]:  # calentamiento
                motor.buscar_hibrido(nombre, v, c["query_text"], top_k, bm25=modo)
            t = []
            for _ in range(10):
                for c, v in cons:
                    t0 = time.perf_counter()
                    motor.buscar_hibrido(nombre, v, c["query_text"], top_k, bm25=modo)
                    t.append((time.perf_counter() - t0) * 1000)
            latencia[f"hibrido{sufijo_modo[modo]}"] = {"p50": metricas.percentil(t, 50), "p95": metricas.percentil(t, 95), "mediciones": len(t)}
        latencia["construccion_indice_bm25_aplicacion_s"] = round(construccion_s, 2)
        latencia["documentos_indice_bm25_aplicacion"] = len(indice)
        latencia["que_mide"] = {
            "hibrido": "BM25 de la aplicación (índice ya construido) + búsqueda del vector en el motor + fusión RRF en Python",
            **{
                f"hibrido{sufijo_modo[m]}": f"una sola consulta a {motor.nombre}: {motor.descripcion_bm25[m]} + vector, fusionados por el motor"
                for m in motor.bm25_motor
            },
        }

        salida = {
            "configuracion": {
                "motor": motor.nombre,
                "proveedor": args.proveedor,
                "modelo": emb.modelo,
                "representacion": rep,
                "coleccion": nombre,
                "k_rrf": h["k_rrf"],
                "candidatos_por_ranking": h["candidatos"],
                "bm25_evaluados": modos_bm25,
                "bm25_aplicacion": "Okapi BM25 (k1=1,5, b=0,75) sin raíz de palabras, sobre la payload de la colección",
                "bm25_motor": motor.descripcion_bm25.get("motor"),
                **({"texto_tsvector": motor.descripcion_bm25["tsvector"]} if "tsvector" in motor.bm25_motor else {}),
                "orden_en_empate": "aplicación y PostgreSQL: mejor posición y, a igualdad, el denso; Qdrant: el suyo",
            },
            "media": {s: r["media"] for s, r in res.items()},
            **{f"barrido_k_rrf{sufijo_modo[m]}": barridos[m] for m in modos_bm25},
            "frente_al_denso": {s: _frente_al_denso(res, s) for s in res if s != "denso"},
            "por_consulta": por_consulta,
            "latencia_ms": latencia,
            "entorno": _entorno(motor),
        }
        _guardar_json(EXPERIMENTOS / f"hibrido__{_etiqueta(motor.nombre, nombre)}.json", salida)
        for s in res:
            filas.append({"motor": motor.nombre, "proveedor": args.proveedor, "representacion": rep, "sistema": s, **res[s]["media"]})

    sufijo = "__muestra" if args.muestra else ""
    _guardar_json(EXPERIMENTOS / f"comparativa_hibrida__{_prefijo_motor(motor.nombre)}{args.proveedor}{sufijo}.json", filas)
    tabla = pd.DataFrame(filas)[["representacion", "sistema", "ndcg_at_10", "recall_at_10", "mrr_at_10"]]
    print("\n" + tabla.to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    return 0


# --------------------------------------------------------------------------- eventos


def _estado_afectados(motor: motores.Motor, nombre: str, ids: list[str]) -> dict:
    return {i: (p.get("catalog_version"), p.get("title")) for i, p in motor.leer(nombre, ids).items()}


def _esperar(condicion, limite_s: float = 10.0) -> float | None:
    """Repite la lectura hasta que se cumple la condición; devuelve los ms o None si no ocurre."""
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < limite_s:
        if condicion():
            return (time.perf_counter() - t0) * 1000
        time.sleep(0.05)
    return None


def eventos(args) -> int:
    motor = motores.crear(args.motor)
    nombre = config.nombre_coleccion(args.proveedor, args.representacion, args.muestra)
    emb = embeddings.crear(args.proveedor)
    ev = datos.leer_csv("eventos_catalogo.csv")
    ev["sequence"] = ev["sequence"].astype(int)
    ev = ev.sort_values("sequence")
    ids = ev.record_id.tolist()
    recuento_inicial = motor.contar(nombre)
    # Alta o actualización se decide con el catálogo original, no con el estado actual de la
    # colección: así la clasificación y el recuento esperado no dependen de ejecuciones previas.
    catalogo = datos.leer_catalogo(args.muestra).set_index("record_id")
    existian = set(catalogo.index)

    def aplicar() -> list[dict]:
        registro = []
        for f in ev.to_dict("records"):
            if f["operation"] == "UPSERT":
                tipo = "actualizacion" if f["record_id"] in existian else "alta"
                texto = datos.texto_producto(f, args.representacion)
                v = emb.codificar([texto], "documento")[0]
                motor.upsert(nombre, f["record_id"], v, datos.payload_producto(f, texto))
            elif f["operation"] == "DELETE":
                tipo = "eliminacion"
                motor.borrar(nombre, f["record_id"])
            else:
                raise ValueError(f"Operación desconocida en {f['event_id']}: {f['operation']}")
            registro.append({"sequence": f["sequence"], "event_id": f["event_id"], "tipo": tipo, "product_id": f["product_id"]})
        return registro

    registro = aplicar()
    estado_1 = _estado_afectados(motor, nombre, ids)
    recuento_1 = motor.contar(nombre)
    aplicar()  # segunda ejecución: no debe cambiar nada
    estado_2 = _estado_afectados(motor, nombre, ids)
    recuento_2 = motor.contar(nombre)

    # Visibilidad: lectura por ID y búsqueda (densa y cada híbrida) con el propio texto del producto.
    # Los DELETE no traen texto: se busca con el texto que tenía en el catálogo original.
    # La híbrida con el BM25 en la aplicación se comprueba de dos formas: con el índice que la
    # aplicación reconstruye tras sus escrituras y con uno nuevo leído de la colección (otro proceso).
    modos_bm25 = motor.modos_bm25()
    otro_proceso = motores.crear(motor.nombre)
    verificacion = []
    for f in ev.to_dict("records"):
        tipo = next(r["tipo"] for r in registro if r["event_id"] == f["event_id"])
        fuente = catalogo.loc[f["record_id"]].to_dict() if tipo == "eliminacion" else f
        texto = datos.texto_producto(fuente, args.representacion)
        v = emb.codificar([texto], "documento")[0]

        def por_id():
            p = motor.leer(nombre, [f["record_id"]]).get(f["record_id"])
            if tipo == "eliminacion":
                return p is None
            return p is not None and p.get("catalog_version") == int(f["catalog_version"]) and p.get("title") == f["title"]

        def visible(ids: list[str]) -> bool:
            return (f["product_id"] not in ids) if tipo == "eliminacion" else (f["product_id"] in ids)

        def por_busqueda():
            return visible([r.product_id for r in motor.buscar_vector(nombre, v, 10)])

        def por_hibrida(m, modo):
            return lambda: visible([r.product_id for r in m.buscar_hibrido(nombre, v, texto, 10, bm25=modo)])

        fila = {
            "sequence": f["sequence"],
            "tipo": tipo,
            "product_id": f["product_id"],
            "visible_por_id_ms": _esperar(por_id),
            "visible_por_busqueda_ms": _esperar(por_busqueda),
        }
        for modo in modos_bm25:
            fila[f"visible_hibrida_{modo}_ms"] = _esperar(por_hibrida(motor, modo))
        fila["visible_hibrida_aplicacion_otro_proceso_ms"] = _esperar(por_hibrida(otro_proceso, "aplicacion"))
        verificacion.append(fila)

    fallos = [x for x in verificacion if any(x[k] is None for k in x if k.startswith("visible_"))]
    esperado = len(catalogo) + sum(r["tipo"] == "alta" for r in registro) - sum(r["tipo"] == "eliminacion" for r in registro)
    informe = {
        "coleccion": nombre,
        "motor": motor.nombre,
        "recuento_inicial": recuento_inicial,
        "recuento_tras_1a_ejecucion": recuento_1,
        "recuento_tras_2a_ejecucion": recuento_2,
        "recuento_esperado": esperado,
        "idempotente": estado_1 == estado_2 and recuento_1 == recuento_2,
        "operaciones": {t: sum(r["tipo"] == t for r in registro) for t in ["actualizacion", "eliminacion", "alta"]},
        "verificacion": verificacion,
        "fallos_de_visibilidad": fallos,
        "nota": motor.nota_escrituras,
    }
    _guardar_json(EXPERIMENTOS / f"eventos__{_etiqueta(motor.nombre, nombre)}.json", informe)
    ok = informe["idempotente"] and recuento_2 == esperado and not fallos
    print(f"Recuento {recuento_inicial} → {recuento_1} → {recuento_2} (esperado {esperado}); idempotente={informe['idempotente']}; fallos de visibilidad={len(fallos)}")
    return 0 if ok else 1


# --------------------------------------------------------------------------- duplicados


def _jaccard(a: str, b: str) -> float:
    x, y = set(lexico.tokenizar(a or "")), set(lexico.tokenizar(b or ""))
    return len(x & y) / len(x | y) if x | y else 0.0


def _candidatos(motor: motores.Motor, nombre: str, emb, altas: pd.DataFrame, rep: str, n: int = 5) -> list[dict]:
    """Para cada alta, los n productos más próximos según el motor (generación de candidatos)."""
    textos = [datos.texto_producto(f, rep) for f in altas.to_dict("records")]
    vec = emb.codificar(textos, "documento")
    filas = []
    for f, v in zip(altas.to_dict("records"), vec):
        top = motor.buscar_vector(nombre, v, n)
        filas.append(
            {
                "incoming_id": f["incoming_id"],
                "titulo_alta": f["title"],
                "top": [{"product_id": r.product_id, "title": r.title, "score": r.score, "jaccard_titulo": _jaccard(f["title"], r.title)} for r in top],
                "score": top[0].score if top else 0.0,
                "margen": (top[0].score - top[1].score) if len(top) > 1 else 0.0,
                "es_duplicado": (f.get("is_duplicate") or "").lower() == "true" if "is_duplicate" in f else None,
                "referencia": f.get("reference_product_id"),
            }
        )
    return filas


def _decidir(fila: dict, umbral: float, regla: str, delta: float) -> tuple[bool, dict | None]:
    """Devuelve (es duplicado, candidato elegido).

    - "score": el top-1 de Qdrant si su score >= umbral.
    - "score_lexico": igual, pero entre los candidatos que superan el umbral y están a menos de
      `delta` del primero, se elige el de título más parecido (Jaccard de palabras).
    """
    top = fila["top"]
    if not top or top[0]["score"] < umbral:
        return False, None
    if regla == "score":
        return True, top[0]
    cercanos = [c for c in top if c["score"] >= umbral and top[0]["score"] - c["score"] <= delta]
    return True, max(cercanos, key=lambda c: (c["jaccard_titulo"], c["score"]))


def _evaluar_regla(filas: list[dict], umbral: float, regla: str, delta: float) -> dict:
    tp = fp = fn = tn = 0
    errores = []
    for f in filas:
        pred, cand = _decidir(f, umbral, regla, delta)
        resumen = {k: f[k] for k in ["incoming_id", "titulo_alta", "score", "margen", "referencia"]}
        resumen["candidato"] = cand["product_id"] if cand else (f["top"][0]["product_id"] if f["top"] else None)
        resumen["titulo_candidato"] = cand["title"] if cand else (f["top"][0]["title"] if f["top"] else None)
        if pred and f["es_duplicado"] and cand["product_id"] == f["referencia"]:
            tp += 1
        elif pred:
            fp += 1
            errores.append({"tipo": "falso_positivo", **resumen})
            if f["es_duplicado"]:  # duplicado real, pero señala otro producto: también es un falso negativo
                fn += 1
        elif f["es_duplicado"]:
            fn += 1
            errores.append({"tipo": "falso_negativo", **resumen})
        else:
            tn += 1
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"regla": regla, "umbral": umbral, "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0, "errores": errores}


def duplicados(args) -> int:
    cfg = config.cargar()["duplicados"]
    motor = motores.crear(args.motor)
    nombre = config.nombre_coleccion(args.proveedor, args.representacion, args.muestra)
    emb = embeddings.crear(args.proveedor)
    dev = _candidatos(motor, nombre, emb, datos.leer_csv("altas_desarrollo.csv"), args.representacion)

    # Umbrales candidatos: puntos medios entre scores top-1 consecutivos de desarrollo.
    s = sorted({f["score"] for f in dev})
    umbrales = [(a + b) / 2 for a, b in zip(s, s[1:])] or s
    # Se calibran las dos reglas solo con desarrollo, para poder compararlas.
    calibradas = {}
    for regla in ["score", "score_lexico"]:
        evaluadas = [_evaluar_regla(dev, u, regla, cfg["delta_lexico"]) for u in umbrales]
        # Mejor F1; a igualdad, el punto medio del intervalo de umbrales empatados (máximo margen a ambos lados).
        mejor_f1 = max(e["f1"] for e in evaluadas)
        empatados = [e for e in evaluadas if e["f1"] == mejor_f1]
        umbral = (min(e["umbral"] for e in empatados) + max(e["umbral"] for e in empatados)) / 2
        calibradas[regla] = {**_evaluar_regla(dev, umbral, regla, cfg["delta_lexico"]), "barrido": [{k: e[k] for k in ["umbral", "precision", "recall", "f1"]} for e in evaluadas]}

    ev = _candidatos(motor, nombre, emb, datos.leer_csv("altas_evaluacion.csv"), args.representacion)
    destino = _dir_config(motor.nombre, args.proveedor, args.representacion, args.muestra)
    # Una salida por variante de regla, y resultados_duplicados.csv con la regla elegida en config.toml.
    for regla, cal in calibradas.items():
        decisiones = [_decidir(f, cal["umbral"], regla, cfg["delta_lexico"]) for f in ev]
        salida = pd.DataFrame(
            {
                "incoming_id": [f["incoming_id"] for f in ev],
                "predicted_duplicate": ["true" if d else "false" for d, _ in decisiones],
                "matched_product_id": [c["product_id"] if d else "" for d, c in decisiones],
                "score": [round(c["score"] if d else f["score"], 6) for f, (d, c) in zip(ev, decisiones)],
            }
        )
        salida.to_csv(destino / f"resultados_duplicados__{regla}.csv", index=False, lineterminator="\n")
        if regla == cfg["regla"]:
            salida.to_csv(destino / "resultados_duplicados.csv", index=False, lineterminator="\n")
    if _es_oficial(motor.nombre, args.proveedor, args.representacion, args.muestra):
        _publicar(destino, ["resultados_duplicados.csv"])
    _guardar_json(
        EXPERIMENTOS / f"duplicados__{_etiqueta(motor.nombre, nombre)}.json",
        {
            "motor": motor.nombre,
            "regla_elegida": cfg["regla"],
            "delta_lexico": cfg["delta_lexico"],
            "reglas_calibradas_en_desarrollo": {
                r: {k: c[k] for k in ["umbral", "tp", "fp", "fn", "tn", "precision", "recall", "f1", "errores", "barrido"]}
                for r, c in calibradas.items()
            },
            "casos_desarrollo": dev,
            "casos_evaluacion": ev,
        },
    )
    for r, c in calibradas.items():
        marca = " (elegida)" if r == cfg["regla"] else ""
        print(f"{r}{marca}: umbral {c['umbral']:.4f} P={c['precision']:.3f} R={c['recall']:.3f} F1={c['f1']:.3f} (TP={c['tp']} FP={c['fp']} FN={c['fn']} TN={c['tn']})")
    print(f"Evaluación: {int((salida.predicted_duplicate == 'true').sum())} de {len(salida)} marcadas como duplicado")
    return 0


# --------------------------------------------------------------------------- resultados


def _busqueda_configurada() -> str:
    """Etiqueta de la búsqueda elegida en config.toml: densa, hibrida-aplicacion, hibrida-motor o hibrida-tsvector."""
    cfg = config.cargar()
    return "densa" if cfg["busqueda"]["modo"] == "densa" else f"hibrida-{cfg['hibrido']['bm25']}"


def resultados(args) -> int:
    """Ficheros de resultados con cada búsqueda que admite el motor (sufijo __<búsqueda>) y, sin
    sufijo, con la elegida en config.toml ([busqueda] modo y [hibrido] bm25)."""
    motor = motores.crear(args.motor)
    nombre = config.nombre_coleccion(args.proveedor, args.representacion, args.muestra)
    emb = embeddings.crear(args.proveedor)
    consultas = datos.leer_csv("consultas_evaluacion.csv")
    filtradas = datos.leer_csv("consultas_filtradas.csv")
    destino = _dir_config(motor.nombre, args.proveedor, args.representacion, args.muestra)
    elegida = _busqueda_configurada()
    variantes = motor.variantes_busqueda()
    if elegida not in [e for e, _, _ in variantes]:
        raise motores.NoDisponibleEnMotor(f"La búsqueda {elegida!r} de config.toml no existe en {motor.nombre}")
    correcto = True
    for etiqueta, modo, bm25 in variantes:
        filas = []
        for c in consultas.to_dict("records"):
            res = motor.buscar(nombre, emb, c["query_text"], 10, modo=modo, bm25=bm25)
            ids = [r.product_id for r in res]
            if len(ids) != 10 or len(set(ids)) != 10:
                raise RuntimeError(f"{c['evaluation_id']} ({etiqueta}): el ranking no tiene 10 IDs únicos")
            filas += [{"evaluation_id": c["evaluation_id"], "rank": r.posicion, "product_id": r.product_id, "score": round(r.score, 6)} for r in res]
        tabla = pd.DataFrame(filas)
        tabla.to_csv(destino / f"resultados_busqueda__{etiqueta}.csv", index=False, lineterminator="\n")

        # Consultas filtradas: comprobar que todos los resultados son de la marca pedida.
        informe = []
        for c in filtradas.to_dict("records"):
            res = motor.buscar(nombre, emb, c["query_text"], 10, marca=c["filter_value"], modo=modo, bm25=bm25)
            informe.append(
                {
                    "workload_id": c["workload_id"],
                    "consulta": c["query_text"],
                    "marca": c["filter_value"],
                    "busqueda": etiqueta,
                    "resultados": len(res),
                    "todos_de_la_marca": all(r.brand == c["filter_value"] for r in res),
                    "top": [r.dict() for r in res],
                }
            )
        _guardar_json(destino / f"consultas_filtradas__{etiqueta}.json", informe)
        if etiqueta == elegida:
            tabla.to_csv(destino / "resultados_busqueda.csv", index=False, lineterminator="\n")
            _guardar_json(destino / "consultas_filtradas.json", informe)
        for x in informe:
            print(f"{etiqueta:20s} {x['workload_id']} marca={x['marca']}: {x['resultados']} resultados, todos de la marca={x['todos_de_la_marca']}")
        correcto = correcto and all(x["todos_de_la_marca"] and x["resultados"] > 0 for x in informe)
    log.info("resultados_busqueda.csv y consultas_filtradas.json de %s: búsqueda %s", destino.relative_to(config.RAIZ), elegida)
    if _es_oficial(motor.nombre, args.proveedor, args.representacion, args.muestra):
        _publicar(destino, ["resultados_busqueda.csv", "consultas_filtradas.json"])
    return 0 if correcto else 1


# --------------------------------------------------------------------------- búsqueda


def buscar(args) -> int:
    motor = motores.crear(args.motor)
    nombre = config.nombre_coleccion(args.proveedor, args.representacion, args.muestra)
    res = motor.buscar(
        nombre, embeddings.crear(args.proveedor), args.consulta, args.top_k, args.marca,
        modo=args.modo, bm25=args.bm25, reordenar=args.reordenar,
    )
    if not res:
        print("Sin resultados" + (f": ningún producto activo de la marca {args.marca!r}" if args.marca else ""))
    for r in res:
        print(f"{r.posicion:2d}  {r.score:.4f}  {r.product_id}  [{r.brand}]  {(r.title or '')[:90]}")
    return 0


def reordenar(args) -> int:
    from aurum import reordenacion

    return reordenacion.orden_reordenar(args)


def limpiar(args) -> int:
    borradas = motores.crear(args.motor).limpiar(confirmar=args.confirmar)
    print("Borradas: " + (", ".join(borradas) if borradas else "ninguna (usa --confirmar)"))
    return 0
