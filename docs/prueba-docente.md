# Guía para ejecutar la prueba

Cómo ejecutar el sistema de principio a fin y dónde encontrar lo que produce.

## Objetivo de la práctica

Aurum Market necesita dos recorridos sobre un catálogo de 15.000 productos en español, sin modelos generativos:

- **Descubrimiento semántico:** dada una consulta en lenguaje natural, devolver un top-10 ordenado, opcionalmente restringido a una marca.
- **Control de altas:** dada una ficha nueva, recuperar el producto más parecido y decidir si es un duplicado que debe revisarse antes de publicarse.

El sistema ingiere el catálogo en una base de datos vectorial, aplica los eventos de cambio del catálogo (altas, actualizaciones y bajas), mide la calidad de la búsqueda con las consultas de desarrollo y genera los ficheros de resultados de la evaluación.

## Entorno recomendado: la imagen publicada

Lo más práctico es descargar la imagen ya construida y ejecutar la **configuración recomendada**, que es la que trae el repositorio. Solo hace falta Docker y una clave de OpenAI.

```bash
# 1. Clonar el repositorio y entrar en él
git clone https://github.com/serpegon11710-byte/pontia-bbdd-vectorial.git
cd pontia-bbdd-vectorial

# 2. Datos y clave
#    - copiar la carpeta de datos en datos/ (ver «Dónde van los datos»)
cp .env_template .env               # y escribir OPENAI_API_KEY

# 3. Imagen de la aplicación y motores
docker pull ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu
docker tag ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu aurum:cpu
docker compose up -d                # Qdrant y Chroma

# 4. La prueba, en el orden del protocolo
docker compose run --rm app ingestar      # catálogo inicial: embeddings (con caché) e índice
docker compose run --rm app evaluar       # métricas con las consultas de desarrollo
docker compose run --rm app eventos       # cambios del catálogo, con verificación de visibilidad
docker compose run --rm app duplicados    # altas de desarrollo (calibración) y de evaluación
docker compose run --rm app resultados    # ranking de las consultas de evaluación y consultas filtradas

# 5. Limpiar
docker compose run --rm app limpiar --confirmar   # borra solo las colecciones de la actividad; sin --confirmar no borra nada
docker compose down                               # para los motores; con -v borra también sus volúmenes
```

- **La configuración recomendada** (motor, modelo, representación y regla de duplicados) y el porqué están en [Conclusiones](conclusiones.md), con la transcripción de su `config.toml`. Si se cambia `config.toml` o se usan las opciones de las órdenes, se ejecuta otra configuración.
- **El orden importa.** `evaluar` mide sobre el catálogo inicial, porque los juicios de relevancia se hicieron sobre él; los eventos se aplican después ([Metodología](analisis/metodologia.md#5-orden-de-ejecución)). Para repetir la prueba desde el principio, la primera orden es `ingestar --recrear`.
- **Tiempo y coste.** La primera ingesta con OpenAI tarda unos 8 minutos y es la única que paga llamadas a la API: los embeddings quedan en `cache/` y las ejecuciones siguientes los reutilizan. Con la caché llena, `ingestar` tarda de 2 a 5 minutos, unos 3 de media (escritura e índices), `evaluar` minuto y medio y el resto, de segundos a un par de minutos ([Tiempos de referencia](instalacion/README.md#tiempos-de-referencia)).
- **Sin clave de OpenAI**, la prueba funciona con el modelo local añadiendo `-e AURUM_PROVEEDOR=local` a cada `docker compose run`. No es la configuración recomendada, y su primera ingesta tarda más de una hora en CPU.

- **La imagen tiene que ser de la misma entrega que el repositorio.** Lo indica su label OCI `org.opencontainers.image.version`. Cómo comprobarlo y qué hacer si no coincide: [A qué entrega pertenece la imagen](instalacion/README.md#a-qué-entrega-pertenece-la-imagen).

Otras formas de instalarlo (construir la imagen o ejecutar la aplicación en el equipo) están en [Instalación](instalacion/README.md).

## Dónde van los datos

La carpeta `datos/` **no se versiona**: contiene el material de la actividad, y el repositorio es público. Hay que copiarla en la raíz del repositorio con esta estructura:

```
datos/
├── catalogo_productos.csv.gz
├── catalogo_muestra.csv
├── consultas_desarrollo.csv
├── relevancias_desarrollo.csv
├── consultas_evaluacion.csv
├── consultas_filtradas.csv
├── eventos_catalogo.csv
├── altas_desarrollo.csv
├── altas_evaluacion.csv
└── manifest.json
```

Los nombres y las columnas son los que fija el enunciado de la actividad. Otros datos funcionan si los respetan. La carpeta y los nombres de los dos catálogos se pueden cambiar en `[datos]` de `config.toml`; los demás nombres son fijos. `manifest.json` contiene los checksums SHA-256 de los ficheros originales de la actividad.

## Qué produce

Los ficheros de la entrega quedan en la raíz de `resultados/`:

| Fichero | Contenido | Orden |
|---|---|---|
| `resultados_busqueda.csv` | Top-10 de cada consulta de evaluación con la búsqueda de `config.toml` (la híbrida integrada): `evaluation_id`, `rank`, `product_id`, `score` | `resultados` |
| `consultas_filtradas.json` | Resultados de las consultas con filtro de marca, y si todos son de la marca pedida | `resultados` |
| `resultados_duplicados.csv` | Decisión para cada alta de evaluación: `incoming_id`, `predicted_duplicate`, `matched_product_id` (vacío si no es duplicado) y `score` | `duplicados` |
| `metricas_desarrollo.json` | nDCG@10, Recall@10 y MRR@10 de desarrollo, baseline BM25, fidelidad del índice y latencia | `evaluar` |

**El `score` de la búsqueda híbrida es el de la fusión RRF**, no una similitud coseno: la suma de `1 / (60 + posición)` en el ranking del vector y en el de BM25. Ronda 0,03 en las primeras posiciones y solo sirve para ordenar. La detección de duplicados no lo usa: compara con la similitud coseno de los vectores.

En la carpeta de cada configuración (`resultados/<proveedor>__<representacion>/`) quedan además los resultados con cada búsqueda: `resultados_busqueda__densa.csv`, `__hibrida-aplicacion.csv` y `__hibrida-motor.csv`, con sus `consultas_filtradas__<busqueda>.json`.

Cada orden muestra además un resumen en la consola. El detalle de cada ejecución (métricas por consulta, eventos, calibración de duplicados) queda en `resultados/experimentos/`; su formato está en [Ficheros de resultados](analisis/README.md#ficheros-de-resultados).
