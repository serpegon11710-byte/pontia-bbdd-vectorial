# Instalar el modelo de embeddings local

Alternativa a OpenAI sin clave ni coste por uso. Su análisis frente a OpenAI está en [Modelo local frente a cloud](../analisis/local-vs-cloud.md).

| Propiedad | Valor |
|---|---|
| Modelo | `intfloat/multilingual-e5-small` |
| Dimensión | 384 |
| Longitud máxima | 512 tokens (los textos más largos se cortan) |
| Prefijos | `query: ` en las consultas y `passage: ` en los productos, como requiere la familia e5 |
| Ejecución | CPU, con `torch` |
| Tamaño en disco | ~470 MB |

## Lo que hace falta

- **En el equipo:** las dependencias del proyecto (`sentence-transformers` y `torch`, ver [Instalación](README.md#dependencias-de-python)).
- **En contenedor:** nada; la imagen ya lleva `torch` para CPU.

El modelo no se descarga a mano: la primera vez que se usa, `sentence-transformers` lo descarga de Hugging Face y lo guarda en su caché, fuera del repositorio. Las ejecuciones siguientes no necesitan conexión.

| Opción | Dónde queda el modelo |
|---|---|
| En el equipo | `~/.cache/huggingface` (en Windows, `C:\Users\<usuario>\.cache\huggingface`) |
| En contenedor | Volumen `aurum_huggingface` |

Para descargarlo por adelantado, en el equipo:

```bash
python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('intfloat/multilingual-e5-small')"
```

## Usarlo

`--proveedor local` en cada orden, o `AURUM_PROVEEDOR=local` (ver [prioridad](README.md#prioridad)). Por ejemplo, en contenedor:

```bash
docker compose run --rm -e AURUM_PROVEEDOR=local app ingestar
```

Calcular los embeddings del catálogo en CPU lleva tiempo (ver [Tiempos de referencia](README.md#tiempos-de-referencia)); con la caché, solo la primera vez. Hugging Face puede avisar de que las descargas sin token tienen un límite de peticiones más bajo: para un único modelo público no hace falta token.
