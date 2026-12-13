"""El equipo en el que se mide: lo necesario para comparar resultados de dos equipos."""

from __future__ import annotations

import os
import platform
import subprocess
import sys


def memoria_total_gib() -> float | None:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Estado(ctypes.Structure):
            _fields_ = [("longitud", wintypes.DWORD), ("carga", wintypes.DWORD)] + [
                (c, ctypes.c_ulonglong) for c in ("total", "libre", "c1", "c2", "c3", "c4", "c5")]

        estado = Estado()
        estado.longitud = ctypes.sizeof(estado)
        ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(estado))
        return round(estado.total / 2**30, 1)
    try:
        return round(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**30, 1)
    except (ValueError, OSError, AttributeError):
        return None


def docker(formato: str) -> str | None:
    try:
        r = subprocess.run(["docker", "info", "--format", formato], capture_output=True, text=True, timeout=60)
        return r.stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def equipo() -> dict:
    memoria_docker = docker("{{.MemTotal}}")
    nucleos_docker = docker("{{.NCPU}}")
    return {
        "sistema": platform.platform(),
        "procesador": platform.processor(),
        "nucleos_logicos": os.cpu_count(),
        "memoria_gib": memoria_total_gib(),
        "docker_memoria_gib": round(int(memoria_docker) / 2**30, 1) if memoria_docker else None,
        "docker_nucleos": int(nucleos_docker) if nucleos_docker else None,
        "python": platform.python_version(),
    }
