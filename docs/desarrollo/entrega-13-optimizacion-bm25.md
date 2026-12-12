# Entrega 13: optimización del BM25 de la aplicación

## Por qué

La híbrida con el BM25 en la aplicación tarda casi el doble que la integrada y construye su índice en cada proceso ([entrega 8](entrega-08-hibrida-en-la-aplicacion.md)). La pregunta de esta entrega: ¿qué parte de ese coste se puede quitar sin cambiar el ranking?

## Qué se hizo

- [`scripts/experimentos/medir_bm25.py`](../../scripts/experimentos/medir_bm25.py): desglosa la búsqueda actual (densa, filtro, BM25 y fusión) y mide las variantes una a una y combinadas, en Qdrant y Chroma.
- El índice incremental de la prueba está en el propio script. Comprueba que, tras borrar 100 documentos, da lo mismo que un índice construido desde cero.
- **La aplicación (`aurum/`) no cambia.** Por eso esta entrega no publica imagen: se usa la de la entrega 12 (`entrega-12-opensearch`).
- Los scripts de medición pasan a `scripts/experimentos/`, con su documento: [Experimentos](../analisis/experimentos.md). El generador del informe y los de las gráficas siguen en `scripts/`.
- Una prueba nueva, en `tests/test_documentacion.py`, falla si el informe tiene una lista que el generador del PDF convertiría en un párrafo (sin línea en blanco delante o con sangría que no es de 4 espacios).

## Qué salió

El detalle está en [Optimización del BM25](../analisis/optimizacion-bm25.md) y, resumido, en el anexo H del informe. En Qdrant con OpenAI · `completo`:

- La consulta baja de 75 a 65 ms con todo combinado; la integrada tarda 34 ms.
- El arranque baja de unos 9 s a 1,4 s con el índice guardado en disco.
- Actualizar un documento cuesta menos de 1 ms, frente a reconstruir el índice.

## Cambio de nomenclatura en el informe

Desde esta entrega, el informe y la documentación evitan expresiones que sitúan el texto en el día en que se escribe, como «hoy», porque dejan de ser ciertas. Un dato que vale para un momento se refiere a él («a fecha de este informe»), y dos situaciones se distinguen por lo que las distingue («sin optimizar» y «optimizado»). Las entregas anteriores conservan el texto con el que se publicaron.

## Qué falló y cómo se resolvió

La primera medición completa se descartó por dos fallos de diseño del script:

- La variante «incremental» usaba además los filtros precalculados, así que no medía una optimización sola; y faltaba la combinación de todas.
- Cada tiempo de arranque era una única medición, y variaban mucho entre ejecuciones.

Se corrigió el script (la incremental calcula el filtro en cada consulta, se añadió «todo combinado» y cada medida de arranque se repite 5 veces) y se repitió la medición entera. Los números publicados son los de la segunda.

## Limitaciones

- Las diferencias de unos pocos milisegundos por consulta están dentro del ruido.
- Ninguna variante está en la aplicación.
- Cómo crecen estos costes con el tamaño del catálogo queda sin medir.
