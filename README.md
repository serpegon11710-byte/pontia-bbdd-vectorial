# Aurum Market: búsqueda semántica y control de catálogo

[![Pruebas](https://github.com/serpegon11710-byte/pontia-bbdd-vectorial/actions/workflows/pruebas.yml/badge.svg)](https://github.com/serpegon11710-byte/pontia-bbdd-vectorial/actions/workflows/pruebas.yml)

Práctica académica de la asignatura **Bases de Datos Vectoriales** (Pontia). Sistema de búsqueda semántica de productos y de detección de altas duplicadas para el catálogo de una tienda, Aurum Market, construido sobre una base de datos vectorial y sin modelos generativos.

## Objetivos

- **Búsqueda semántica:** devolver el top-10 de productos para una consulta en lenguaje natural, con filtro de marca opcional.
- **Control de altas:** decidir si una ficha nueva duplica un producto existente.
- **Base de datos vectorial:** ingesta idempotente, índice HNSW, filtros dentro de la consulta y cambios del catálogo (altas, actualizaciones y bajas) visibles de inmediato.
- **Evaluación:** medir la calidad con métricas de ranking, compararla con un baseline léxico (BM25) y atribuir cada error a su capa (representación, índice, datos o consistencia).
- **Comparación de configuraciones:** cuatro motores (Qdrant, Chroma, PostgreSQL con pgvector y OpenSearch), dos modelos de embeddings (OpenAI y uno local) y dos representaciones del texto, además de una búsqueda híbrida.

## Dónde está lo que pide el enunciado

El README es un índice: cada requisito del enunciado está desarrollado por completo en el documento enlazado, que forma parte de la entrega. Para evaluar un punto, sigue su enlace.

- **Requisitos e instalación limpia:** [Instalación](docs/instalacion/README.md). La forma preferida es [descargar la imagen](docs/instalacion/README.md#1-descargar-la-imagen); cada motor tiene su guía ([Qdrant](docs/instalacion/qdrant.md), [Chroma](docs/instalacion/chroma.md), [PostgreSQL](docs/instalacion/postgres.md), [OpenSearch](docs/instalacion/opensearch.md)), igual que el [modelo local](docs/instalacion/modelo-local.md).
- **Recorrido principal** (preparar el entorno, levantar el motor, ingerir, evaluar y limpiar): [Guía para ejecutar la prueba](docs/prueba-docente.md#entorno-recomendado-la-imagen-publicada).
- **Variables:** [Variables de entorno](docs/instalacion/README.md#variables-de-entorno); la plantilla sin secretos es [`.env_template`](.env_template).
- **Comandos:** [Cómo se ejecutan las órdenes](docs/instalacion/README.md#cómo-se-ejecutan-las-órdenes).
- **Tiempos aproximados:** [Tiempos de referencia](docs/instalacion/README.md#tiempos-de-referencia).
- **Fallos previsibles:** [Fallos previsibles](docs/instalacion/README.md#fallos-previsibles).
- **Configuración reproducible:** [`config.toml`](config.toml); su significado, en [Parámetros de configuración](docs/instalacion/README.md#parámetros-de-configuración), y la de la ejecución final, en [Conclusiones](docs/conclusiones.md#transcripción-de-configtoml).
- **Pruebas mínimas** (IDs, lotes, filtros, mutaciones y formato de resultados): [Pruebas automáticas](docs/instalacion/README.md#pruebas-automáticas).
- **Separación del código** (datos, embeddings, almacenamiento, búsqueda y evaluación): [Módulos y scripts](docs/arquitectura.md#módulos-y-scripts).
- **Artefactos de resultados:** [Qué produce](docs/prueba-docente.md#qué-produce).
- **Diagrama de arquitectura:** [Arquitectura](docs/arquitectura.md).
- **Informe:** [informe/informe.pdf](informe/informe.pdf).

## Ejecutar la prueba

[Guía para ejecutar la prueba](docs/prueba-docente.md): descargar la imagen, dónde poner los datos, las órdenes en orden y qué ficheros produce.

## Instalación

[Instalación](docs/instalacion/README.md): la imagen publicada (la forma preferida), construirla o ejecutar la aplicación en el equipo; cada motor y el modelo local; y los parámetros de configuración.

## Análisis y resultados

[Análisis y resultados](docs/analisis/README.md): metodología, tabla de resultados, gráficas y análisis por motor, por parámetro de configuración y del modelo local frente al de OpenAI.

## Conclusiones

La configuración recomendada es **Qdrant con embeddings de OpenAI `text-embedding-3-small` sobre el texto completo del producto, búsqueda híbrida con el BM25 integrado en Qdrant y la regla de duplicados `score_lexico`**.

La búsqueda híbrida integrada:
- mejora a la densa (nDCG 0,650 frente a 0,625);
- tarda lo mismo que ella;
- ve los cambios del catálogo y aplica los filtros en la misma consulta.

Sin reordenación: un cross-encoder sobre los primeros candidatos apenas la mejora y, en CPU, añade segundos a cada consulta.

Resultados, motivos y transcripción de su `config.toml` en [Conclusiones](docs/conclusiones.md). El informe de la práctica está en [informe/informe.pdf](informe/informe.pdf), con su fuente en [informe/informe.md](informe/informe.md).

## Arquitectura y desarrollo

- [Arquitectura](docs/arquitectura.md): diagrama del sistema, flujo de ingesta, búsqueda, cambios y duplicados, y qué hace cada módulo.
- [Desarrollo](docs/desarrollo/README.md): las entregas (cada una es un commit con su etiqueta de Git) y la bitácora de cada una, como anexo cronológico.
