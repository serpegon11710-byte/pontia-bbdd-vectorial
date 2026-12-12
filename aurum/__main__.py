"""Línea de órdenes: python -m aurum <orden> [opciones]. Ver `python -m aurum --help`."""

from __future__ import annotations

import argparse
import logging
import sys

from aurum import config


def _parser() -> argparse.ArgumentParser:
    cfg = config.cargar()
    p = argparse.ArgumentParser(prog="python -m aurum", description="Aurum Market sobre Qdrant, Chroma, PostgreSQL y OpenSearch")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="orden", required=True)

    def motor(sp):
        sp.add_argument("--motor", default=cfg["motor"]["por_defecto"], choices=["qdrant", "chroma", "postgres", "opensearch"], help="base de datos vectorial")

    def comunes(sp, varias_repr: bool = False):
        motor(sp)
        sp.add_argument("--proveedor", default=cfg["embeddings"]["proveedor"], choices=["openai", "local"])
        if varias_repr:
            sp.add_argument("--representaciones", nargs="+", default=cfg["representacion"]["comparadas"])
        else:
            sp.add_argument("--representacion", default=cfg["representacion"]["final"])
        sp.add_argument("--muestra", action="store_true", help="usar catalogo_muestra.csv (1.500 productos)")

    sp = sub.add_parser("ingestar", help="calcular embeddings (con caché) e ingerir en el motor")
    comunes(sp, varias_repr=True)
    sp.add_argument("--recrear", action="store_true", help="borrar y reconstruir la colección desde cero")

    sp = sub.add_parser("evaluar", help="métricas de desarrollo, baseline BM25, fidelidad ANN y latencia")
    comunes(sp, varias_repr=True)

    sp = sub.add_parser("hibrido", help="búsqueda híbrida BM25 + vectores (RRF) frente a cada uno por separado")
    comunes(sp, varias_repr=True)

    sp = sub.add_parser("buscar", help="búsqueda interactiva de una consulta")
    comunes(sp)
    sp.add_argument("consulta")
    sp.add_argument("--marca")
    sp.add_argument("--top-k", type=int, default=cfg["busqueda"]["top_k"])
    sp.add_argument("--modo", choices=["densa", "hibrida"], help="búsqueda; por defecto, [busqueda] modo de config.toml")
    sp.add_argument(
        "--bm25", choices=["aplicacion", "motor", "tsvector"],
        help="dónde se calcula la parte de texto de la híbrida (tsvector: solo PostgreSQL); por defecto, [hibrido] bm25",
    )
    sp.add_argument(
        "--reordenar", action=argparse.BooleanOptionalAction, default=None,
        help="reordenar con cross-encoder; por defecto, [reordenacion] activa",
    )

    sp = sub.add_parser("reordenar", help="calidad y latencia de la reordenación con cross-encoder sobre cada búsqueda")
    comunes(sp, varias_repr=True)
    sp.add_argument("--modelos", nargs="+", default=cfg["reordenacion"]["comparados"], help="cross-encoders a comparar")
    sp.add_argument("--repeticiones-latencia", type=int, default=3, help="repeticiones para medir la latencia; 0 = solo calidad (la latencia ya medida se conserva)")
    sp.add_argument(
        "--busquedas", nargs="+", metavar="BUSQUEDA",
        help="solo estas búsquedas de base (densa, hibrida-aplicacion, hibrida-motor, hibrida-tsvector); por defecto, todas las del motor. "
        "Lo ya evaluado con la misma configuración se conserva en el JSON",
    )

    sp = sub.add_parser("eventos", help="aplicar eventos_catalogo.csv y verificar visibilidad")
    comunes(sp)

    sp = sub.add_parser("duplicados", help="calibrar la regla con desarrollo y decidir la evaluación")
    comunes(sp)

    sp = sub.add_parser("resultados", help="generar los ficheros de resultados de la entrega")
    comunes(sp)

    sp = sub.add_parser("limpiar", help="borrar las colecciones de la actividad (desactivado sin --confirmar)")
    motor(sp)
    sp.add_argument("--confirmar", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    # Peticiones HTTP de OpenAI (httpx) y de Hugging Face (httpx2): solo avisos y errores.
    for nombre in ("httpx", "httpx2"):
        logging.getLogger(nombre).setLevel(logging.WARNING)
    from aurum import ordenes

    try:
        return getattr(ordenes, args.orden)(args) or 0
    except Exception as e:  # mensaje claro en lugar de una traza para los errores previstos
        from aurum.almacen import MotorNoDisponible
        from aurum.busqueda import ColeccionVacia
        from aurum.embeddings import ProveedorNoDisponible
        from aurum.motores import NoDisponibleEnMotor

        if isinstance(e, (MotorNoDisponible, ProveedorNoDisponible, ColeccionVacia, NoDisponibleEnMotor, FileNotFoundError)):
            logging.error("%s", e)
            return 2
        raise


if __name__ == "__main__":
    sys.exit(main())
