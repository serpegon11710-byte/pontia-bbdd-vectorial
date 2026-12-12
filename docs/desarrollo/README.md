# Desarrollo: bitácora por entrega

Registro cronológico de cómo se construyó el sistema: qué se hizo en cada entrega, en qué orden, qué falló y cómo se resolvió. Es un anexo histórico, **no la documentación vigente**. Cada entrada describe el repositorio tal como estaba en su entrega: puede citar ficheros, órdenes o recomendaciones que después cambiaron, y repite datos que hoy están en otros documentos. Lo vigente está en el [README](../../README.md) y en el resto de `docs/`.

## Entregas

Cada entrega es un commit con una etiqueta de Git del mismo título:

```bash
git tag -n                            # lista las etiquetas con su título
git checkout entrega-1-openai-local   # el repositorio tal como estaba en esa entrega
```

| Entrega | Título del commit | Etiqueta | Estado | Bitácora |
|---|---|---|---|---|
| 1 | Entrega 1: ejercicio completo con OpenAI y modelo local | `entrega-1-openai-local` | Hecha (en plazo) | [Investigación y desarrollo](entrega-1-investigacion-y-desarrollo.md), [pruebas con OpenAI](entrega-1-pruebas-openai.md) y [con el modelo local](entrega-1-pruebas-modelo-local.md) |
| 2 | Entrega 2: aplicación en Docker con torch y selección de proveedor | `entrega-2-docker` | Hecha | [Integrar torch en Docker](entrega-2-torch-en-docker.md) |
| 3 | Entrega 3: imagen de la aplicación publicada en ghcr.io | `entrega-3-ghcr` | Hecha | [Generación de la imagen](entrega-3-imagen-ghcr.md) |
| 4 | Entrega 4: pruebas automáticas en GitHub Actions | `entrega-4-ci` | Hecha | [Integración continua](entrega-4-integracion-continua.md) |
| 5 | Entrega 5: Chroma como segundo motor y comparación de 8 configuraciones | `entrega-5-chroma` | Hecha | [Chroma como segundo motor](entrega-5-chroma.md) |
| 6 | Entrega 6: búsqueda híbrida BM25 + vectores | `entrega-6-hibrida` | Hecha | [Búsqueda híbrida](entrega-6-busqueda-hibrida.md) |
| 7 | Entrega 7: documentación reorganizada por lector | `entrega-7-documentacion` | Hecha | [Documentación reorganizada](entrega-7-documentacion.md) |
| 8 | Entrega 8: búsqueda híbrida en la aplicación, en tres entornos | `entrega-8-hibrida` | Hecha | [Búsqueda híbrida en la aplicación](entrega-8-hibrida-en-la-aplicacion.md) |
| 9 | Entrega 9: mediciones de tiempo repetidas | `entrega-9-tiempos` | Hecha | [Mediciones de tiempo repetidas](entrega-9-mediciones-de-tiempo.md) |
| 10 | Entrega 10: reordenación con cross-encoder | `entrega-10-reordenacion` | Hecha | [Reordenación con cross-encoder](entrega-10-reordenacion.md) |
| 11 | Entrega 11: PostgreSQL como motor (pgvector y pg_search) | `entrega-11-postgresql` | Hecha | [PostgreSQL como tercer motor](entrega-11-postgresql.md) |
| 12 | Entrega 12: OpenSearch como cuarto motor | `entrega-12-opensearch` | Hecha | [OpenSearch como cuarto motor](entrega-12-opensearch.md) |

La entrega 1 es la presentada dentro del plazo; las siguientes son ampliaciones sobre el mismo repositorio.
