# Entrega 14: cómo crecen los tiempos con el catálogo

## Por qué

Todas las mediciones anteriores usan el catálogo de 15.000 productos, y la [entrega 13](entrega-13-optimizacion-bm25.md) dejó sin medir cómo crecen los costes con su tamaño. La pregunta: ¿qué pasa con 1.500, 15.000 y 150.000 productos, y cambia la recomendación?

## Qué se hizo

- [`scripts/experimentos/medir_escala.py`](../../scripts/experimentos/medir_escala.py): mide una combinación de motor, tamaño y texto en una colección temporal y la borra.
- [`lanzar_escala.py`](../../scripts/experimentos/lanzar_escala.py): lanza la medición completa, cada combinación en su proceso y con un solo motor en marcha.
- [`equipo.py`](../../scripts/experimentos/equipo.py): anota el equipo en los resultados, para comparar con otro.
- [`scripts/grafica_escala.py`](../../scripts/grafica_escala.py): la gráfica de latencia.
- La medición pasó de dos motores a los cuatro y se amplió con la búsqueda con filtro de marca, la fidelidad del índice, un vocabulario creciente y una segunda pasada de los tamaños pequeños.
- **La aplicación (`aurum/`) no cambia.** Por eso esta entrega no publica imagen: se usa la de la entrega 12 (`entrega-12-opensearch`).

## Qué salió

El detalle está en [Cómo crecen los tiempos con el catálogo](../analisis/escala.md) y, resumido, en el anexo I del informe. Con 150.000 productos y OpenAI · `completo`:

- La híbrida integrada de Qdrant sigue en 60 ms; la de la aplicación sube a 338 ms y optimizada se queda en 336 ms.
- Cada proceso tarda de 64 a 81 s en construir el índice BM25, que ocupa 2,1 GB.
- OpenSearch es el que menos crece, con unas tres veces más memoria que Qdrant.
- La recomendación no cambia.

## Qué falló y cómo se resolvió

- La primera prueba no llegó a crear nada: las colecciones temporales empezaban por `escala__`, y la aplicación solo gestiona las que empiezan por `aurum__`. Pasaron a llamarse `aurum__escala__<tamaño>`, y el script borra solo la suya.
- El script tenía los dos índices de la aplicación en memoria a la vez, demasiado con 150.000 productos en un equipo de 16 GB. La híbrida optimizada se mide ahora en una segunda fase, con la densa repetida como referencia.

## Limitaciones

- Los 150.000 productos son copias artificiales y se midieron una sola vez.
- La memoria del equipo fue justa a esa escala.
- El resto de límites, en [el análisis](../analisis/escala.md#límites).
