"""Exploración rápida de los datos de la actividad: recuentos, nulos y longitudes.

Uso: python scripts/explorar_datos.py
"""

from pathlib import Path

import pandas as pd

DATOS = Path(__file__).resolve().parent.parent / "datos"


def main() -> None:
    cat = pd.read_csv(DATOS / "catalogo_productos.csv.gz", dtype=str, keep_default_na=False)
    print("Catálogo:", cat.shape)
    print("IDs únicos record_id/product_id:", cat.record_id.nunique(), cat.product_id.nunique())
    for col in ["title", "brand", "color", "locale", "text", "catalog_version", "active"]:
        vacios = (cat[col].str.strip() == "").sum()
        print(f"  {col:16s} vacíos={vacios:6d}  ejemplos={cat[col].value_counts().head(3).to_dict()}")
    largo = cat.text.str.len()
    print("Longitud de text (caracteres): p50=%d p90=%d max=%d" % (largo.median(), largo.quantile(0.9), largo.max()))
    print("Con HTML (<p>, <br>...):", cat.text.str.contains(r"<[a-zA-Z/][^>]*>", regex=True).sum())
    print("Con 'Marca: .' vacía:", cat.text.str.contains(r"Marca: \.", regex=True).sum())
    print("Marcas distintas:", cat.brand.nunique())

    ev = pd.read_csv(DATOS / "eventos_catalogo.csv", dtype=str, keep_default_na=False)
    print("\nEventos por operación:", ev.operation.value_counts().to_dict())
    print(ev[["sequence", "operation", "product_id", "catalog_version", "active"]].to_string())

    rel = pd.read_csv(DATOS / "relevancias_desarrollo.csv", dtype=str)
    print("\nRelevancias por etiqueta:", rel.esci_label.value_counts().to_dict())
    print("Juicios en el catálogo:", rel.product_id.isin(cat.product_id).sum(), "de", len(rel))
    print("Juicios por consulta:", rel.groupby("query_id").size().to_dict())

    fil = pd.read_csv(DATOS / "consultas_filtradas.csv", dtype=str)
    for v in fil.filter_value:
        print(f"Filtro marca={v!r}: exactos={(cat.brand == v).sum()}, sin mayúsculas={(cat.brand.str.lower() == v.lower()).sum()}")

    alt = pd.read_csv(DATOS / "altas_desarrollo.csv", dtype=str, keep_default_na=False)
    print("\nAltas desarrollo:", alt.is_duplicate.value_counts().to_dict())


if __name__ == "__main__":
    main()
