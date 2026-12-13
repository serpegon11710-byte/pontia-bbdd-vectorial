"""Lanza la medición de escala completa, tal como se hizo para el análisis.

Cada combinación de motor, tamaño, texto y pasada va en un proceso propio (así la memoria máxima es
la de esa combinación) y con un solo motor en marcha: los contenedores de los demás motores se
paran y, al terminar, se vuelven a arrancar todos.

    python scripts/experimentos/lanzar_escala.py [--motores qdrant chroma opensearch postgres]
        [--pasadas 2] [--sin-150000] [--salida escala.json] [--solo-mostrar]

Con `--solo-mostrar` escribe las órdenes sin ejecutar nada. Las opciones de la medición están en
medir_escala.py. La salida se completa combinación a combinación: si se interrumpe, se puede
relanzar y lo ya medido se sustituye o se conserva. Para medir en otro equipo, usa otro nombre con
`--salida` y así no se mezclan los resultados.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
MOTORES = ("qdrant", "chroma", "opensearch", "postgres")


def combinaciones(motores, pasadas: int, grande: bool):
    """Primero los tamaños pequeños, en todas las pasadas; después 150.000, una vez por texto."""
    for pasada in range(1, pasadas + 1):
        for motor in motores:
            for tamano in (1500, 15000):
                yield motor, tamano, "repetido", pasada
    if grande:
        for motor in motores:
            for texto in ("repetido", "creciente"):
                yield motor, 150000, texto, 1


def contenedor(orden: str, motor: str) -> None:
    subprocess.run(["docker", orden, f"aurum-{motor}"], check=(orden == "start"), capture_output=True)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--motores", nargs="+", default=list(MOTORES), choices=list(MOTORES))
    p.add_argument("--pasadas", type=int, default=2)
    p.add_argument("--sin-150000", action="store_true", dest="sin_grande")
    p.add_argument("--salida", default="escala.json")
    p.add_argument("--solo-mostrar", action="store_true")
    args = p.parse_args()

    fallos, en_marcha = [], None
    try:
        for motor, tamano, texto, pasada in combinaciones(args.motores, args.pasadas, not args.sin_grande):
            orden = [sys.executable, str(CARPETA / "medir_escala.py"), "--motores", motor, "--tamanos", str(tamano),
                     "--textos", texto, "--pasada", str(pasada), "--salida", args.salida]
            if args.solo_mostrar:
                print(" ".join(["python", f"scripts/experimentos/medir_escala.py", *orden[2:]]))
                continue
            if motor != en_marcha:
                for otro in MOTORES:
                    if otro != motor:
                        contenedor("stop", otro)
                contenedor("start", motor)
                en_marcha = motor
            print(f"--- {motor} {tamano} {texto} pasada {pasada}", flush=True)
            if subprocess.run(orden).returncode != 0:
                fallos.append((motor, tamano, texto, pasada))
    finally:
        if not args.solo_mostrar:
            for motor in MOTORES:
                subprocess.run(["docker", "start", f"aurum-{motor}"], capture_output=True)
    if fallos:
        print(f"Combinaciones que fallaron: {fallos}")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
