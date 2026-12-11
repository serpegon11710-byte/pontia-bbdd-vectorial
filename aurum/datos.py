"""Lectura de los ficheros de la actividad y construcción del texto que se codifica.

Política de valores ausentes: todos los CSV se leen como texto sin interpretar "NA"/"nan";
una celda vacía (o solo con espacios) se convierte en None. En la payload de Qdrant los
ausentes se guardan como null, nunca como la cadena "nan" ni como "".
"""

from __future__ import annotations

import html
import re
from pathlib import Path

import pandas as pd

from aurum import config

_ETIQUETA_HTML = re.compile(r"<[^>]+>")
_ESPACIOS = re.compile(r"\s+")

COLUMNAS_PRODUCTO = ["record_id", "product_id", "title", "brand", "color", "locale", "text", "catalog_version", "active"]


def _dir_datos() -> Path:
    return config.ruta(config.cargar()["datos"]["directorio"])


def leer_csv(nombre: str) -> pd.DataFrame:
    """Lee un CSV de datos/ como texto; las celdas vacías pasan a None."""
    ruta = _dir_datos() / nombre
    if not ruta.exists():
        raise FileNotFoundError(f"No se encuentra {ruta}. Copia la carpeta de datos de la actividad en datos/ (ver README).")
    df = pd.read_csv(ruta, dtype=str, keep_default_na=False)
    df = df.apply(lambda col: col.str.strip())
    return df.replace({"": None})


def leer_catalogo(muestra: bool = False) -> pd.DataFrame:
    cfg = config.cargar()["datos"]
    return leer_csv(cfg["catalogo_muestra"] if muestra else cfg["catalogo_completo"])


def limpiar_texto(texto: str | None) -> str:
    """Quita HTML y entidades, y normaliza los espacios. Un ausente da cadena vacía."""
    if not texto:
        return ""
    texto = html.unescape(texto)
    texto = _ETIQUETA_HTML.sub(" ", texto)
    return _ESPACIOS.sub(" ", texto).strip()


def texto_producto(fila: dict, representacion: str) -> str:
    """Texto que se codifica para un producto según la representación elegida.

    - "titulo": título y marca. Es lo que ve una persona en el listado; corto y con poco ruido.
    - "completo": el campo `text` del catálogo (título, marca, color, características y
      descripción) sin HTML ni espacios repetidos. Más contexto, pero también más ruido.
    """
    titulo = limpiar_texto(fila.get("title"))
    if representacion == "titulo":
        marca = limpiar_texto(fila.get("brand"))
        return f"{titulo}. Marca: {marca}" if marca else titulo
    if representacion == "completo":
        return limpiar_texto(fila.get("text")) or titulo
    raise ValueError(f"Representación desconocida: {representacion!r}")


def payload_producto(fila: dict, texto: str | None = None) -> dict:
    """Metadatos que se guardan junto al vector. Tipos normalizados y ausentes como None.

    `texto` es el texto de la representación que se codificó: se guarda en el motor para que la
    búsqueda híbrida lo puntúe con BM25 sobre el estado actual de la colección (entrega 8).
    """
    version = fila.get("catalog_version")
    activo = fila.get("active")
    payload = {
        "product_id": fila.get("product_id"),
        "title": fila.get("title"),
        "brand": fila.get("brand"),
        "color": fila.get("color"),
        "locale": fila.get("locale"),
        "catalog_version": int(version) if version else None,
        "active": str(activo).lower() == "true" if activo is not None else None,
    }
    if texto is not None:
        payload["texto"] = texto
    return payload
