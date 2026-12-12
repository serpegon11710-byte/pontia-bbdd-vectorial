# Entrega 7: documentación reorganizada por lector

Hasta la entrega 6, la documentación seguía el orden en que se fue trabajando: un documento por fase (`docs/01` a `docs/09`) y un README que lo reunía todo (entregas, resultados, instalación, órdenes, datos, formatos y costes). Para saber cómo ejecutar la prueba o cuál era la configuración recomendada había que recorrer varios documentos.

La entrega 7 la reorganiza según quién la lee, sin cambiar el código de la aplicación.

## Criterios

- **Por lector.** Quien ejecuta la prueba, quien instala, quien quiere los resultados y quien quiere saber cómo se hizo tienen cada uno su documento.
- **Una sola fuente para cada dato (SSOT).** Cada número, parámetro o instrucción vive en un solo documento; los demás enlazan. Los resultados de calidad están en una tabla única, y los documentos de análisis la comentan sin copiarla. Quedan fuera de esta regla la bitácora (esta carpeta, que es histórica) y el informe en PDF, que se lee sin el repositorio.
- **`config.toml` no documenta.** Solo lleva valores y dos líneas que remiten a los documentos que explican cada parámetro y por qué se eligió cada valor.
- **La configuración recomendada es la que trae el repositorio**, y [Conclusiones](../conclusiones.md) la transcribe. La documentación no pide «no tocar» `config.toml`: si se cambia, se ejecuta otra configuración, y la transcripción permite volver a la recomendada.

## Dónde quedó cada cosa

| Antes | Ahora |
|---|---|
| README: entregas | [Desarrollo](README.md) |
| README: resultados principales | [Análisis y resultados](../analisis/README.md) y [Conclusiones](../conclusiones.md) |
| README: modos de ejecución, órdenes, instalación, variables, caché, tiempos y fallos previsibles | [Instalación](../instalacion/README.md) |
| README: datos | [Guía para ejecutar la prueba](../prueba-docente.md#dónde-van-los-datos) |
| README: dónde quedan los resultados y formato de los JSON | [Análisis y resultados](../analisis/README.md#ficheros-de-resultados) |
| `docs/01` Investigación y desarrollo | Bitácora ([entrega 1](entrega-01-investigacion-y-desarrollo.md)); la tabla de módulos, en [Arquitectura](../arquitectura.md#módulos-y-scripts) |
| `docs/02` Diseño experimental | [Metodología](../analisis/metodologia.md) |
| `docs/03` y `docs/04` Pruebas con OpenAI y con el modelo local | Bitácora ([OpenAI](entrega-01-pruebas-openai.md), [local](entrega-01-pruebas-modelo-local.md)); sus conclusiones, en [Por parámetro](../analisis/por-parametro.md) y [Modelo local frente a cloud](../analisis/local-vs-cloud.md) |
| `docs/05` a `docs/09` | Bitácora de las entregas 2 a 6; sus conclusiones, en [Por motor](../analisis/por-motor.md), [Por parámetro](../analisis/por-parametro.md) e [Instalación](../instalacion/README.md) |
| Comentarios explicativos de `config.toml` | [Parámetros de configuración](../instalacion/README.md#parámetros-de-configuración) |

## La búsqueda híbrida no es la recomendada

La entrega 6 midió que la búsqueda híbrida mejora a la densa en todas las configuraciones. Aun así, la configuración recomendada sigue siendo la densa, y el análisis lo explica en [Por qué no se recomienda todavía](../analisis/por-parametro.md#por-qué-no-se-recomienda-todavía): su BM25 no ve los eventos ni aplica los filtros, y la aplicación no la usa al buscar ni al generar los resultados. Corregirlo es la entrega 8.

## Otros cambios

- **`config.toml` montado en el contenedor.** `docker-compose.yml` monta el `config.toml` del repositorio (solo lectura) en el contenedor de la aplicación. Antes, la aplicación en contenedor usaba el que llevaba la imagen, así que cambiar el fichero no tenía efecto sin reconstruirla.
- **Pruebas de la documentación** (`tests/test_documentacion.py`): todos los enlaces relativos de los Markdown apuntan a un fichero que existe, y la transcripción de [Conclusiones](../conclusiones.md) coincide con `config.toml`. Esta última solo se ejecuta en GitHub Actions, donde el repositorio está tal como se publicó; en local se salta, porque `config.toml` puede estar cambiado a propósito.
- **Informe autocontenido.** El informe en PDF se lee sin el repositorio: incluye la configuración recomendada con su `config.toml` y cómo descargar la imagen y ejecutar la prueba, y ya no enlaza a los Markdown.
- **La imagen no cambia.** El código de la aplicación es el de la entrega 6; la imagen publicada sigue siendo la de la entrega 6.
