# Aurum Market: búsqueda semántica y control de catálogo

**Informe de la práctica · Bases de Datos Vectoriales · Pontia · diciembre de 2026**

Este informe narra el problema, las alternativas probadas, la arquitectura final, los resultados y la decisión recomendada. Los anexos explican cómo ejecutar el sistema (anexo A) y transcriben la configuración recomendada (anexo B). Se lee por sí solo, sin el repositorio.

## 1. Problema y contrato del sistema

Aurum Market necesita dos recorridos sobre un catálogo de 15.000 productos en español:

- **Descubrimiento semántico:** dada una consulta en lenguaje natural, devolver un top-10 ordenado, opcionalmente restringido a una marca.
- **Control de altas:** dada una ficha nueva, recuperar el producto más parecido y decidir si es un duplicado que debe revisarse antes de publicarse.

El sistema se expone como una línea de comandos (`python -m aurum <orden>`) con una orden por paso: `ingestar`, `evaluar`, `buscar`, `eventos`, `duplicados`, `resultados` y `limpiar`. Cada resultado de búsqueda devuelve `posicion`, `product_id`, `record_id`, `title`, `brand`, `color`, `catalog_version` y `score`. Los errores previstos tienen tratamiento explícito: colección vacía o inexistente, filtro sin resultados (lista vacía, no error), proveedor de embeddings no disponible (clave rechazada, sin red, límite de peticiones) y motor no levantado; todos terminan con un mensaje claro y código de salida 2. No se usa ningún modelo generativo.

## 2. Datos y saneamiento

El catálogo tiene un campo `text` (título, marca, color, características y descripción, con HTML) y metadatos. La exploración inicial mostró HTML y entidades en el texto, valores ausentes como celdas vacías, y consultas con negaciones y atributos concretos («sin taladro», «tacón medio», «talla grande»).

- **Limpieza:** se quitan etiquetas HTML y entidades y se normalizan los espacios.
- **Valores ausentes:** una celda vacía se convierte en `None` en Python y en `null` en Qdrant, con la misma política en todo el sistema. Ningún texto vacío llega al modelo: si una representación queda vacía, se usa el título, y el módulo de embeddings rechaza los textos vacíos.
- **Identificadores:** el `record_id` (UUID estable del manifiesto) es el ID del punto en Qdrant; el `product_id` va en el payload.

## 3. Arquitectura

```mermaid
flowchart LR
    D["datos/<br/>CSV del docente"] --> T["datos.py<br/>limpieza y<br/>representaciones"]
    T --> E["embeddings.py<br/>OpenAI o e5-small"]
    E <--> C[("caché SQLite")]
    E --> A["almacen.py<br/>upsert por record_id<br/>espera de indexación"]
    A --> Q[("Qdrant 1.20.3<br/>HNSW coseno<br/>índices de payload<br/>índice de texto BM25")]
    B["búsqueda híbrida<br/>vector + BM25, RRF<br/>filtro de marca"] --> Q
    O["ordenes.py<br/>ingestar · evaluar · eventos<br/>duplicados · resultados"] --> A
    O --> B
    O --> L["lexico.py<br/>BM25"]
    B --> M["metricas.py"]
    L --> M
    O --> R["resultados/"]
```

| Decisión | Elección | Motivo |
|---|---|---|
| Motor | Qdrant 1.20.3 en Docker, SDK nativo `qdrant-client` | Expone recuento y estado de indexación, permite configurar el HNSW y filtrar por payload dentro de la consulta |
| Colecciones | Una por proveedor y representación: `aurum__<proveedor>__<representacion>` | Las configuraciones se comparan sin interferir entre sí; la limpieza solo toca el prefijo `aurum__` |
| Métrica y score | Coseno sobre vectores normalizados a norma 1 | El score es una similitud (más alto = más parecido), no una distancia; con norma 1, coseno y producto escalar coinciden |
| Índice | HNSW con `m = 16`, `ef_construct = 128` y `hnsw_ef = 128` en búsqueda | Valores estándar para 15.000 vectores; su efecto se mide contra búsqueda exacta |
| Umbral de indexación | 100 KB | Qdrant aplica el umbral **por segmento**: con el valor inicial de 1.000 KB, la muestra quedó en estado `green` con 0 vectores indexados; la espera de indexación lo detectó |
| Payload | Índices sobre `brand`, `product_id` y `active`, y el texto del producto con un índice de texto BM25 (raíz de palabras en español) | El filtro de marca se ejecuta en la base de datos durante la búsqueda, y la búsqueda híbrida se resuelve en una sola consulta (anexo D) |
| Caché de embeddings | SQLite, clave = modelo + tipo + texto | Cada texto se paga o calcula una sola vez; reconstruir una colección no cuesta nada |

**Ingesta idempotente y verificación.** La ingesta va por lotes (128 textos para embeddings, 256 puntos para Qdrant) con `upsert` y `wait=True` sobre el `record_id`: repetirla sobrescribe los mismos puntos. Antes de aceptar consultas, el sistema espera a que la colección esté en `green`, con el recuento esperado y todos los vectores indexados; si no ocurre en 300 s, falla en lugar de buscar sobre un índice incompleto. La colección se reconstruye desde cero con `--recrear`.

## 4. Alternativas probadas

Se comparan dos variables, cada una por separado:

- **Representación textual** (qué se codifica): `titulo` (título y marca) frente a `completo` (el campo `text` limpio).
- **Proveedor de embeddings:** OpenAI `text-embedding-3-small` (1.536 dimensiones, hasta 8.191 tokens) frente a `intfloat/multilingual-e5-small` en local (384 dimensiones, 512 tokens, prefijos `query:` y `passage:` obligatorios), en CPU.

Las cuatro combinaciones se comparan con un **baseline BM25** propio (`k1 = 1,5`, `b = 0,75`, sin acentos) sobre las mismas dos representaciones. El protocolo es idéntico para todas: mismas consultas, mismas métricas, mismo índice y mismo orden de ejecución.

**Métricas.** nDCG@10 con la relevancia graduada ESCI (E = 3, S = 2, C = 1, I = 0). Para Recall@10 y MRR@10 se consideran relevantes **Exact y Substitute**: un sustituto resuelve la necesidad de quien busca; un complemento, no. La elección no cambia entre experimentos. Los productos sin juicio cuentan como irrelevantes, y se registra qué fracción del top-10 tiene juicio, porque una cobertura baja infravalora a los sistemas.

**Orden de ejecución.** Las métricas se calculan sobre el **catálogo original**, porque los juicios se hicieron sobre él: las altas de los eventos no tienen juicio y, si estuvieran cargadas, ocuparían posiciones como irrelevantes. Los eventos, los duplicados y el ranking ciego se calculan después, sobre el **catálogo final**.

## 5. Resultados de recuperación

| Sistema | nDCG@10 | Recall@10 | MRR@10 | Top-10 con juicio |
|---|---|---|---|---|
| BM25 · titulo | 0,530 | 0,196 | 0,828 | 52 % |
| BM25 · completo | 0,552 | 0,187 | 0,750 | 61 % |
| local · titulo | 0,540 | 0,199 | 0,646 | 59 % |
| local · completo | 0,526 | 0,207 | 0,719 | 54 % |
| OpenAI · titulo | 0,580 | 0,199 | 0,875 | 58 % |
| **OpenAI · completo** | **0,625** | **0,232** | **0,875** | 61 % |

- **OpenAI · completo es la mejor configuración en las tres métricas** y la única que supera con claridad a BM25 (+0,073 de nDCG). Con OpenAI, añadir la descripción mejora (+0,045 respecto a `titulo`): el modelo aprovecha el contexto adicional.
- **El modelo local apenas mejora a BM25**, y con `completo` queda por debajo (sección 8).
- **El Recall@10 es bajo en todos los sistemas por construcción:** varias consultas tienen más de diez productos relevantes juzgados, así que un top-10 no puede recuperarlos todos.
- **Con 8 consultas, una sola consulta mueve la media unas 0,04:** las diferencias pequeñas no son concluyentes.

**Fidelidad del ANN.** Para las 24 consultas de desarrollo y filtradas, el top-10 del HNSW coincide al 100 % con el de la búsqueda exacta (`exact=True`), en las cuatro colecciones. Con este tamaño y `hnsw_ef = 128`, el índice no pierde nada: los errores de ranking vienen del modelo o de los datos, no del índice.

**Latencia.** Mediana de 30–34 ms y p95 de 46–56 ms por búsqueda, según la colección (OpenAI · completo: p50 33,7 ms, p95 55,6 ms). Se midieron 480 búsquedas por colección (24 consultas × 20 repeticiones, tras 5 de calentamiento), con el vector de la consulta ya calculado, en un portátil con Intel i7-6700HQ (4 núcleos), Windows 10, Python 3.13 y Qdrant en Docker en el mismo equipo, con la CPU libre. Describe esta ejecución; no es una comparación entre proveedores.

**Filtros.** Las cuatro consultas con restricción de marca (Einhell, Apple, NIKE, SAMSUNG) devuelven diez resultados, todos de la marca pedida, en las cuatro configuraciones. El filtro forma parte de la consulta a Qdrant (condición de payload junto con `active = true`), no de un filtrado posterior, por lo que nunca reduce el top-10 si hay productos suficientes.

## 6. Mutaciones del catálogo

Los 24 eventos (8 altas, 8 actualizaciones y 8 eliminaciones) se aplican en orden de `sequence` con `upsert` y `delete` por `record_id`, y se aplican dos veces para comprobar la idempotencia. Altas y actualizaciones se distinguen contra el catálogo original.

- **Recuento:** 15.000 → 15.000 → 15.000 (8 altas y 8 bajas se compensan), igual al esperado; la segunda aplicación no cambia nada.
- **Visibilidad:** cada operación se comprueba por lectura por ID y por búsqueda vectorial (una baja debe dejar de aparecer al buscar su propio texto). Los 24 eventos fueron visibles, como máximo, en 19 ms por ID y 70 ms por búsqueda; el sistema reintenta durante 10 s antes de declarar un fallo y lo informa.

## 7. Detección de duplicados

**Regla.** Qdrant genera los 5 candidatos más próximos al texto de la ficha nueva. Es duplicado si el score del primero supera un umbral calibrado **solo con `altas_desarrollo.csv`**: el punto medio del intervalo de umbrales con mejor F1, para dejar margen a ambos lados. Se comparan dos variantes de *qué* producto se señala:

- `score`: siempre el primer candidato.
- `score_lexico` (elegida): entre los candidatos que superan el umbral y están a menos de 0,03 del primero, el de título más parecido (Jaccard de palabras).

| Configuración | Umbral | Precision | Recall | F1 (desarrollo) |
|---|---|---|---|---|
| OpenAI · completo, `score` | 0,7352 | 0,857 | 0,857 | 0,857 |
| **OpenAI · completo, `score_lexico`** | **0,7352** | **1,000** | **1,000** | **1,000** |

La diferencia es un único caso, DEV-DUP-001: el primer candidato era otra talla del mismo producto (XL en lugar de S), y la referencia correcta tenía el score más bajo porque los eventos habían modificado su ficha. La variante léxica resuelve el desempate. Su riesgo es acotado: solo cambia qué producto se señala, nunca si hay duplicado, así que no puede añadir falsos positivos ni perder duplicados. La mejora se apoya en un solo caso, y así se declara.

**Coste de los errores.** Un falso negativo publica un duplicado: fragmenta reseñas y stock y degrada la búsqueda; es el error más caro y el que más debe vigilarse. Un falso positivo sobre un producto realmente nuevo retrasa una alta legítima hasta que alguien la revisa: cuesta tiempo de revisión y ventas aplazadas, pero es recuperable. Señalar la variante equivocada de un duplicado real cuesta poco, porque el alta va igualmente a revisión. Por eso el umbral se sitúa en el centro del intervalo y no en su extremo alto.

**Evaluación.** Con la regla y el umbral fijados en desarrollo, se marcan 2 de las 14 altas de evaluación, cada una con su candidato y score. Al listar los resultados se vio que los identificadores de evaluación revelan la clase (`EVAL-DUP-…` y `EVAL-NEW-…`). Esa información **no se ha usado**: ningún parámetro se ajustó después de verla. Si los identificadores son fiables, la regla es conservadora en evaluación, y lo honesto es declararlo en lugar de reajustarla.

## 8. Atribución de errores

El oráculo exacto descarta el índice como causa en todas las consultas, y el análisis por consulta permite asignar cada fallo a su capa:

| Fallo | Capa | Evidencia |
|---|---|---|
| «botines marrones mujer tacón medio» (nDCG 0,41 con OpenAI) | Representación | Recupera botines marrones de mujer con cualquier tacón: el vecino exacto ya ignora el atributo «tacón medio» |
| «estantes sin taladro habitacion» con e5-small · completo (0,10 frente a 0,83 con OpenAI) | Representación | Llena el top-10 de libros y discos con textos de 7 a 17 tokens y «sin» en el título («La buena cocina sin sal»). Los 30 Exact tienen textos largos (275–769 tokens) y el 24 % de los textos `completo` supera el límite de 512 tokens. El modelo pequeño premia los textos cortos y la coincidencia superficial con «sin» |
| «disfraz halloween talla grande hombre» (nDCG 0 en todos los sistemas densos) | Datos | El único producto juzgado como Exact es una blusa de mujer: el juicio es incoherente con la consulta |
| «cámaras bridge baratas» | Representación y datos | La búsqueda deriva hacia cámaras de seguridad y webcams; además, el catálogo no tiene precio, así que «baratas» no puede satisfacerse |
| Altas de los eventos en el top-1 de 4 consultas; DEV-DUP-001 | Consistencia | Tras aplicar los eventos, productos nuevos sin juicio ocupan las primeras posiciones, y una ficha modificada deja de ser el vecino más próximo de su duplicado. Mismo sistema, resultado distinto según el estado leído |

## 9. Comparación de proveedores

| Aspecto | OpenAI `text-embedding-3-small` | Local `multilingual-e5-small` |
|---|---|---|
| Mejor nDCG@10 | 0,625 (`completo`) | 0,540 (`titulo`) |
| Embeddings del catálogo | 3–4 min por representación | 13 min (`titulo`) y 63 min (`completo`) en CPU |
| Coste y dependencias | De pago por token, clave y red; la caché lo paga una sola vez | Gratuito y sin clave, tras descargar unos 470 MB |
| Textos cortados | Ninguno | 24 % de los textos `completo` |
| Umbral de duplicados | 0,74–0,81 | 0,91–0,94 |

Los umbrales no son trasladables: e5-small concentra los scores en valores altos, así que cada modelo necesita su propia calibración. El índice no explica ninguna diferencia (fidelidad 1,000 y latencias equivalentes): las diferencias de calidad vienen de la representación.

## 10. Otras alternativas probadas

El detalle de cada una está en los anexos.

- **Chroma en lugar de Qdrant** (anexo C). Con los mismos vectores y parámetros, la calidad es idéntica; Chroma es unas 7 veces más lento y su imagen, casi 3 veces mayor.
- **Búsqueda híbrida BM25 + vectores** (anexo D). Integrada en Qdrant, supera a la densa en las cuatro configuraciones y tarda lo mismo que ella. Es la búsqueda recomendada.
- **Reordenación con cross-encoder** (anexo E). Mejora poco la búsqueda recomendada (+0,010 a +0,026 de nDCG@10) y, en CPU, le añade entre 14 y 145 s por consulta. No se usa.
- **PostgreSQL con pgvector** (anexo F). Misma calidad densa y menos latencia en local; el filtro de marca exige activar un ajuste. Alternativa viable si pesa usar un servicio gestionado.
- **OpenSearch** (anexo G). Misma calidad densa, latencia menor que la de Qdrant en local y filtro sin ajustes; es el que más memoria y disco ocupa. Alternativa viable si ya se usa para la búsqueda de texto.
- **Optimizar el BM25 de la aplicación** (anexo H). Sin cambiar el ranking, el arranque y las actualizaciones mejoran mucho; la consulta baja poco (de 75 a 65 ms) y sigue lejos de la integrada (34 ms).
- **Crecimiento del catálogo** (anexo I). Con diez veces más productos, la híbrida integrada de Qdrant pasa de 35 a 60 ms y la de la aplicación, de 68 a 338 ms.

## 11. Decisión recomendada para Aurum Market

**Configuración final:**

- OpenAI `text-embedding-3-small` con la representación `completo`.
- Qdrant con HNSW coseno (`m = 16`, `hnsw_ef = 128`).
- **Búsqueda híbrida con el BM25 integrado en Qdrant** (`k = 60`).
- Regla de duplicados `score_lexico`, con umbral 0,7352.

Es la configuración de `config.toml` que genera los ficheros oficiales de `resultados/`. En desarrollo da nDCG@10 0,650, Recall@10 0,250 y MRR@10 0,813, con una latencia de 35 a 40 ms por búsqueda, la misma que la densa.

**Por qué esta configuración:**

- **Modelo y representación.** OpenAI · `completo` es la mejor configuración densa en las tres métricas, la única que supera a BM25 de forma consistente y la que mejor resuelve los duplicados en desarrollo, que usan los vectores densos. El coste de la API es pequeño y la caché evita repetirlo.
- **Búsqueda híbrida integrada** (anexo D). Cumple el contrato con los eventos y los filtros, mejora a la densa en nDCG y Recall (0,650 frente a 0,625) y tarda lo mismo que ella. Frente a la híbrida de la aplicación, empata en calidad con este modelo, es casi el doble de rápida y no necesita mantener un índice en cada proceso.
- **El precio:** pierde algo de MRR frente a la densa (0,813 frente a 0,875), porque en alguna consulta el primer relevante aparece más abajo. Con 8 consultas, la mejora en nDCG es pequeña. Conviene confirmarla con más consultas juzgadas.
- **Sin reordenación** (anexo E). Un cross-encoder sobre los 50 primeros candidatos sube poco el nDCG de esta búsqueda (+0,010 a +0,026) y, en CPU, le añade entre 14 s y 145 s por consulta.

**Alternativa sin coste ni clave:** e5-small con `titulo`, si la dependencia de un proveedor externo no es aceptable. Con la búsqueda híbrida integrada alcanza nDCG 0,654, al nivel de OpenAI; con la densa sola apenas superaba a BM25. Sus umbrales de duplicados se calibran aparte (sección 9).

El `config.toml` de esta configuración, que es el que trae el repositorio, está transcrito en el anexo B, y cómo ejecutarla, en el anexo A.

## 12. Qué cambiaría al crecer el catálogo

- **Latencia y arranque** (anexo I, medido hasta 150.000). La búsqueda híbrida tiene que ir integrada en el motor: con el BM25 en la aplicación, la latencia se multiplica por cinco y cada proceso tarda más de un minuto en estar listo.
- **Índice y memoria.** HNSW no pierde precisión con 15.000 vectores ni con 150.000 copias artificiales; con millones de productos, sí puede. Habría que vigilar la fidelidad frente a búsqueda exacta sobre una muestra fija y ajustar `hnsw_ef` y `m` con esa medida. Para contener la memoria (1.536 dimensiones × 4 bytes ≈ 6 KB por vector), cuantización escalar a int8 con re-puntuación, vectores en disco o un modelo de menor dimensión.
- **Ingesta y cambios.** Pasar de recargas completas a un flujo incremental de eventos, que ya es idempotente por `record_id` (cargar 150.000 productos cuesta de 9 a 21 minutos según el motor). Para cambiar de modelo, construir una colección nueva en paralelo y conmutar con un alias de Qdrant, sin cortar el servicio.
- **Coste de los embeddings.** Recalcular millones de fichas con una API tiene un coste real: la caché por texto y la codificación por lotes pasan a ser imprescindibles, y un modelo local en GPU puede salir más barato.
- **Evaluación.** Ocho consultas no bastan para decidir entre configuraciones parecidas. Con más tráfico, ampliar el conjunto de juicios (también para las altas nuevas, que a fecha de este informe no los tienen) y recalibrar periódicamente el umbral de duplicados, porque la distribución de scores cambia con el catálogo.
- **Filtros.** Mantener índices de payload sobre los campos filtrables y, si los filtros se vuelven muy selectivos, comprobar que el HNSW filtrado sigue encontrando suficientes candidatos (en pgvector, con `iterative_scan`; anexo F).

## 13. Limitaciones

- Ocho consultas de desarrollo y juicios incompletos (entre el 52 % y el 61 % del top-10 tiene juicio): las métricas infravaloran a todos los sistemas y las diferencias pequeñas no son concluyentes.
- La latencia medida es la del motor, consultado desde Python por HTTP en el mismo equipo; no incluye codificar la consulta (llamada a la API o cálculo en CPU).
- La regla léxica de duplicados mejora un único caso de desarrollo.
- Todo se ejecutó en un único equipo; los tiempos describen esta ejecución. Ningún motor se ha probado como servicio gestionado.

## Anexo A. Cómo ejecutar el sistema

La forma más práctica es la imagen publicada de la aplicación, que lleva el código y sus dependencias (con `torch` para CPU). Solo hace falta Docker y una clave de OpenAI.

```bash
git clone https://github.com/serpegon11710-byte/pontia-bbdd-vectorial.git
cd pontia-bbdd-vectorial
# copiar la carpeta de datos de la actividad en datos/
cp .env_template .env                 # y escribir OPENAI_API_KEY

docker pull ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu
docker tag ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu aurum:cpu
docker compose up -d                  # Qdrant, Chroma, PostgreSQL y OpenSearch

docker compose run --rm app ingestar      # catálogo inicial
docker compose run --rm app evaluar       # métricas de desarrollo
docker compose run --rm app eventos       # cambios del catálogo
docker compose run --rm app duplicados    # altas de evaluación
docker compose run --rm app resultados    # ranking de evaluación y consultas filtradas

docker compose run --rm app limpiar --confirmar   # solo las colecciones de la actividad
docker compose down
```

- **Datos.** La carpeta `datos/` no se versiona (el repositorio es público): contiene `catalogo_productos.csv.gz`, `catalogo_muestra.csv`, las consultas, las relevancias, los eventos, las altas y `manifest.json`.
- **Orden.** `evaluar` mide sobre el catálogo inicial y los eventos se aplican después (sección 4). Para repetir desde el principio, la primera orden es `ingestar --recrear`.
- **Configuración.** El contenedor usa el `config.toml` del repositorio, que es el de la configuración recomendada (sección 11 y anexo B). Sin clave de OpenAI, `-e AURUM_PROVEEDOR=local` en cada orden usa el modelo local.
- **Coste y tiempo.** La primera ingesta con OpenAI tarda unos 8 minutos y es la única que paga llamadas a la API: los embeddings quedan en una caché local y las ejecuciones siguientes los reutilizan.
- **Qué produce.** En `resultados/`:
    - `resultados_busqueda.csv`: top-10 de cada consulta de evaluación, con la búsqueda híbrida integrada.
    - `resultados_duplicados.csv`: decisión, producto y score de cada alta de evaluación.
    - `consultas_filtradas.json` y `metricas_desarrollo.json`.
    - Una copia de los resultados por cada búsqueda (`__densa`, `__hibrida-aplicacion`, `__hibrida-motor`) en la carpeta de cada configuración.

La aplicación también puede construirse a partir del `Dockerfile` o ejecutarse en el equipo con Python 3.13 y uv.

**Pruebas automáticas** (`pytest`). Cubren, en los cuatro motores:

- identificadores, lotes, filtros, mutaciones, formato de resultados, colección vacía y limpieza;
- cada variante de la búsqueda híbrida (palabra, marca, inactivos, altas, cambios y bajas).

Cubren también las variables de configuración, la fusión RRF y la coherencia de la documentación (enlaces y transcripción de `config.toml`). Se ejecutan en GitHub Actions en cada push, una vez con cada motor seleccionado.

El repositorio no contiene claves, datos del docente ni volúmenes de los motores.

## Anexo B. `config.toml` de la configuración recomendada

Es el fichero que trae el repositorio y con el que se generaron los resultados.

```toml
# Configuración de la ejecución. Qué es cada parámetro: docs/instalacion/README.md#parámetros-de-configuración
# Por qué estos valores (configuración recomendada): docs/conclusiones.md

[datos]
directorio = "datos"
catalogo_completo = "catalogo_productos.csv.gz"
catalogo_muestra = "catalogo_muestra.csv"

[embeddings]
proveedor = "openai"
modelo_openai = "text-embedding-3-small"
modelo_local = "intfloat/multilingual-e5-small"
lote = 128
cache = "cache/embeddings/embeddings.sqlite"

[representacion]
comparadas = ["titulo", "completo"]
final = "completo"

[motor]
por_defecto = "qdrant"

[qdrant]
url = "http://localhost:6333"
prefijo_coleccion = "aurum"
distancia = "Cosine"
hnsw_m = 16
hnsw_ef_construct = 128
hnsw_ef_busqueda = 128
indexing_threshold_kb = 100
lote_ingesta = 256
espera_indexacion_s = 300

[chroma]
url = "http://localhost:8000"
hnsw_m = 16
hnsw_ef_construct = 128
hnsw_ef_busqueda = 128
lote_ingesta = 256
espera_indexacion_s = 300

[postgres]
# Servidor local de docker-compose.yml (solo escucha en 127.0.0.1). Con Docker, POSTGRES_URL.
url = "postgresql://aurum:aurum@localhost:5432/aurum"
pg_search = true
hnsw_m = 16
hnsw_ef_construct = 128
hnsw_ef_busqueda = 128
iterative_scan = "strict_order"
lote_ingesta = 256

[opensearch]
# Servidor local de docker-compose.yml, sin seguridad y solo en 127.0.0.1. Con Docker, OPENSEARCH_URL.
url = "http://localhost:9200"
hnsw_m = 16
hnsw_ef_construct = 128
hnsw_ef_busqueda = 128
lote_ingesta = 256
espera_indexacion_s = 600

[busqueda]
top_k = 10
modo = "hibrida"

[hibrido]
bm25 = "motor"
idioma_motor = "spanish"
k_rrf = 60
barrido_k = [10, 30, 60, 100]
candidatos = 50

[reordenacion]
activa = false
modelo = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
comparados = ["cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", "BAAI/bge-reranker-v2-m3"]
candidatos = 50
barrido_candidatos = [10, 20, 50]
max_longitud = 512

[duplicados]
regla = "score_lexico"
delta_lexico = 0.03
```

### Comentarios a la configuración

- **Lo que decide la configuración:**
    - `[embeddings] proveedor` (OpenAI);
    - `[representacion] final` (`completo`);
    - `[motor] por_defecto` (Qdrant) y los parámetros de HNSW;
    - `[busqueda] modo` (`hibrida`) con `[hibrido] bm25` (`motor`: el BM25 integrado en Qdrant);
    - `[duplicados] regla` (`score_lexico`).
- **`[representacion] comparadas`** son las representaciones que se ingieren y evalúan para la comparación; los ficheros de resultados se generan con la `final`.
- **El umbral de duplicados no está en el fichero:** se calibra con las altas de desarrollo en cada ejecución (0,7352 con los datos de la actividad).
- **`indexing_threshold_kb`** es el tamaño a partir del cual Qdrant construye el HNSW, y se aplica a cada segmento (sección 3).
- **`[chroma]`, `[postgres]` y `[opensearch]`** repiten los parámetros de HNSW de Qdrant para que la comparación sea del motor. `[postgres] iterative_scan` evita los resultados incompletos con filtros (anexo F), y `pg_search = false` prescinde de esa extensión. La contraseña es la del servidor local de Docker, que solo escucha en `127.0.0.1`.
- **`[hibrido]`:**
    - `bm25` elige dónde se calcula el BM25: `aplicacion` (en Python, en cualquier motor) o `motor` (integrado, en Qdrant, en OpenSearch y en PostgreSQL con pg_search); en PostgreSQL, además, `tsvector`.
    - `idioma_motor` es el idioma de la raíz de palabras del índice de texto de Qdrant.
    - `barrido_k` y `candidatos` solo los usa la comparación del anexo D.
- **Con Chroma**, `bm25 = "motor"` no existe: hay que elegir `aplicacion` o la búsqueda `densa`.
- **`[reordenacion]`:** `activa = false` deja la búsqueda sin cross-encoder (anexo E). El resto de parámetros solo los usan la comparación del anexo E y `buscar --reordenar`.
- **Variables de entorno:** `OPENAI_API_KEY` (en `.env`, a partir de `.env_template`); `AURUM_PROVEEDOR` y `AURUM_MOTOR` cambian el proveedor y el motor sin editar el fichero, y las opciones `--proveedor` y `--motor` de cada orden prevalecen sobre ambos.

## Anexo C. Comparación de motores: Qdrant y Chroma

El protocolo completo se repitió en Chroma 1.5.9 con los mismos vectores (desde la caché, sin llamadas a la API) y los mismos parámetros de HNSW: 2 motores × 2 proveedores × 2 representaciones, 8 configuraciones.

| Aspecto | Qdrant v1.20.3 | Chroma 1.5.9 |
|---|---|---|
| nDCG@10, Recall@10 y MRR@10 | Idénticos en las 4 configuraciones | Idénticos en las 4 configuraciones |
| Fidelidad del top-10 frente a la búsqueda exacta | 1,000 en las 4 | 1,000 en 3; 0,996 en local · `completo` |
| Eventos, filtros de marca y duplicados | Sin fallos; regla `score_lexico` | Mismos resultados y mismos umbrales |
| Latencia de búsqueda, p50 (misma sesión) | 30–34 ms | 236–247 ms |
| Imagen del servidor | 286 MB | 826 MB |

![Latencia de la búsqueda por configuración y motor](../docs/img/comparativa_latencia.png)

Con los mismos vectores, la calidad no depende del motor: las diferencias de calidad vienen del modelo y de la representación (sección 9). Chroma es unas 7 veces más lento y su imagen, casi 3 veces mayor.

## Anexo D. Búsqueda híbrida: BM25 + vectores

El BM25 y el denso fallan en consultas distintas. En «estantes sin taladro habitacion», con el modelo local y `completo`, no comparten ningún producto del top-10: el denso da nDCG 0,095 y el BM25 0,725.

**Cómo se fusionan.** Los dos rankings se fusionan con Reciprocal Rank Fusion (RRF): cada producto suma `1 / (60 + posición)` en cada ranking, con los 50 primeros de cada uno. RRF solo usa posiciones, así que no hace falta normalizar ni ponderar puntuaciones de escalas distintas, algo que con 8 consultas no se podría ajustar.

**Requisito del contrato.** Para ser la búsqueda del sistema, los dos rankings tienen que ver el mismo estado del catálogo y aplicar los mismos filtros. Por eso el texto de cada producto se guarda en la colección, junto a su vector, y los eventos lo actualizan.

**Tres entornos.** Se compararon tres formas de calcular el BM25:

- **En la aplicación, con Qdrant y con Chroma.** Okapi BM25 en Python sobre el texto de la colección, sin raíz de palabras. Es el mismo código en los dos motores.
- **Integrado en Qdrant.** Su índice de texto con puntuación BM25 y raíz de palabras en español. Qdrant busca por texto y por vector y fusiona los dos rankings en una sola consulta, con los filtros en las dos partes.

Chroma 1.5.9 en local no ofrece esta opción: rechaza los índices dispersos y la API de búsqueda que hace la fusión, que solo existen en Chroma Cloud. Una petición para llevarla al Chroma de un nodo sigue abierta sin respuesta del equipo (#6716 en el repositorio de Chroma).

| Configuración | Densa | Aplicación (Qdrant / Chroma) | **Integrada (Qdrant)** | Latencia p50: densa / aplicación / integrada |
|---|---|---|---|---|
| OpenAI · `titulo` | 0,580 | 0,625 / 0,619 | **0,648** | 48 / 46 / 34 ms |
| OpenAI · `completo` | 0,625 | 0,662 / 0,662 | **0,650** | 36 / 61 / 35 ms |
| local · `titulo` | 0,540 | 0,633 / 0,645 | **0,654** | 32 / 45 / 33 ms |
| local · `completo` | 0,526 | 0,585 / 0,589 | **0,645** | 33 / 104 / 40 ms |

*nDCG@10 con `k = 60`. Latencias en Qdrant, con el vector de la consulta ya calculado. La híbrida de la aplicación tarda en Chroma entre 291 y 340 ms.*

![nDCG@10 de la búsqueda híbrida en los tres entornos, con la densa como referencia](../docs/img/comparativa_hibrida.png)

**Resultados:**

- **Contrato.** Los tres entornos ven las altas, los cambios y las bajas, y respetan el filtro de marca en las 8 configuraciones.
- **Mismo código, distinto motor.** Con el BM25 en la aplicación, Qdrant y Chroma dan casi la misma calidad; Chroma es mucho más lento, como en la búsqueda densa (anexo C).
- **Aplicación frente a integrada.**
    - Con OpenAI · `completo` empatan dentro del ruido de 8 consultas; en las otras tres configuraciones gana la integrada.
    - El BM25 de Qdrant, con raíz de palabras, supera por sí solo al de la aplicación (0,636–0,656 frente a 0,530–0,552).
    - La integrada tarda lo mismo que la densa. La de la aplicación hace dos búsquedas y construye su índice BM25 al arrancar cada proceso, entre 2 y 13 s.
- **Frente a la densa.** La integrada la supera en las cuatro configuraciones y con cualquier `k` del barrido (10, 30, 60 y 100). Con ella, modelo y representación apenas importan: todas quedan entre 0,645 y 0,654.

**Un hallazgo de método.** Al evaluar la primera versión de la híbrida, las colecciones guardaban el estado posterior a los eventos. Los productos nuevos, sin juicio de relevancia, entraban en el top-10 y rebajaban el nDCG del denso de 0,625 a 0,535. La evaluación se repitió en el orden del protocolo: catálogo inicial, evaluación y después eventos. Así el denso coincide exactamente con la sección 5.

## Anexo E. Reordenación con cross-encoder

Un cross-encoder lee la consulta y el texto de cada candidato juntos y les da una puntuación de relevancia. Es más preciso que comparar vectores, pero demasiado caro para todo el catálogo, así que se probó como segunda etapa: reordena los 50 primeros candidatos de la búsqueda y se queda con 10. Se compararon dos modelos multilingües en CPU, `mmarco-mMiniLMv2-L12-H384-v1` (ligero, 0,1 B parámetros) y `bge-reranker-v2-m3` (fuerte, 0,6 B), sobre todas las búsquedas de los dos motores, con la representación `completo`.

| Configuración | Búsqueda | Sin reordenar | Ligero | Fuerte |
|---|---|---|---|---|
| OpenAI (los dos motores) | densa | 0,625 | **0,688** | 0,675 |
| | híbrida · aplicación | 0,662 | 0,662 | **0,667** |
| | híbrida · integrada (Qdrant) | 0,650 | 0,660 | **0,676** |
| local, Qdrant | densa | 0,526 | 0,660 | **0,677** |
| | híbrida · integrada | 0,639–0,645 | 0,647 | **0,660** |
| local, Chroma | densa | 0,526 | 0,668 | **0,686** |

*nDCG@10 sobre las 8 consultas de desarrollo. En Qdrant local, la base de la híbrida integrada varió entre dos ejecuciones.*

![Latencia de la reordenación](../docs/img/latencia_reordenacion.png)

- **Calidad.** Cuanto peor es la búsqueda de partida, más ayuda: con los embeddings locales, la densa gana entre 0,13 y 0,16 y supera a OpenAI sin reordenar. Sobre la búsqueda recomendada, +0,010 con el ligero y +0,026 con el fuerte, del orden de lo que mueve una sola consulta. El fuerte, además, baja el MRR@10 a 0,812 en todas las configuraciones.
- **Latencia.** Reordenar 50 candidatos añade 14 s por consulta con el ligero y 145 s con el fuerte, igual en los dos motores, frente a los 35–40 ms de la búsqueda. El equipo no tiene GPU, y las pruebas no se hicieron en un sistema dedicado.
- **Decisión.** La configuración recomendada no reordena. La reordenación sería la línea a estudiar para prescindir de OpenAI con el modelo local, con GPU o con menos candidatos.

## Anexo F. Un tercer motor: PostgreSQL con pgvector

PostgreSQL se puede contratar como servicio gestionado y muchas aplicaciones ya tienen ahí sus datos. Para saber qué se gana y qué se pierde, el protocolo completo se repitió en PostgreSQL 17.12 con pgvector 0.8.7 (vectores e índice HNSW, con los mismos parámetros) y pg_search 0.28.0 (BM25 de ParadeDB), en Docker en el mismo equipo y con los mismos vectores. La híbrida integrada se hace en una sola consulta SQL, con pg_search o con la búsqueda de texto de PostgreSQL (`tsvector`, que no es BM25).

| Configuración (nDCG@10) | Densa | Aplicación | pg_search | `tsvector` | Integrada en Qdrant |
|---|---|---|---|---|---|
| OpenAI · `titulo` | 0,580 | 0,619 | 0,649 | 0,647 | 0,648 |
| OpenAI · `completo` | 0,625 | 0,662 | 0,645 | 0,645 | 0,650 |
| local · `titulo` | 0,540 | 0,645 | 0,660 | 0,654 | 0,654 |
| local · `completo` | 0,526 | 0,589 | 0,626 | 0,613 | 0,645 |

| Aspecto | Qdrant | Chroma | PostgreSQL |
|---|---|---|---|
| Búsqueda densa, p50 (misma sesión) | 32–34 ms | 293–336 ms | 18–19 ms |
| Imagen del servidor | 286 MB | 826 MB | 1,59 GB |

- **Calidad.** La densa es idéntica a la de los otros dos motores, los duplicados dan los mismos umbrales y los eventos se ven sin fallos. Las híbridas integradas quedan cerca de la de Qdrant.
- **Latencia.** PostgreSQL responde en algo más de la mitad del tiempo que Qdrant. La medida incluye el cliente, y Qdrant y Chroma se consultan por HTTP y PostgreSQL por su protocolo binario.
- **El filtro de marca necesita atención.** pgvector filtra *después* de recorrer el índice HNSW. Con `hnsw.iterative_scan = off`, su valor por defecto, una consulta filtrada que pase por el índice puede devolver menos resultados de los pedidos, o ninguno, **sin dar error**. Forzando el uso del índice, con OpenAI · `completo` y top-10:

| `iterative_scan` | Consultas con su marca (4) | Consultas con otra marca (12) |
|---|---|---|
| `off` | 29 de 40 resultados | 3 de 120; 11 listas vacías |
| `strict_order` (el usado) | 40 de 40 | 120 de 120 |
| `relaxed_order` | 40 de 40 | 120 de 120 |

Con un índice sobre la marca, PostgreSQL no usa el HNSW para estas consultas y hace una búsqueda exacta sobre los productos de la marca, sin pérdidas. El riesgo está en los filtros sin índice propio o poco selectivos.

- **Dos ajustes imprescindibles** que no se notan en la calidad: guardar los vectores dentro de la fila (si no, con 1.536 dimensiones no se usa el HNSW y la búsqueda pasa de 18 a 208 ms) y dar al contenedor memoria compartida para construir el índice.

**Decisión.** La configuración recomendada no cambia: es la de una base de datos vectorial. PostgreSQL es una alternativa viable si pesa más aprovechar un servicio gestionado. Amazon RDS y Aurora ofrecen pgvector, pero pg_search no está en sus listas de extensiones (comprobado el 11 de diciembre de 2026); la híbrida tendría que hacerse con `tsvector` o en la aplicación. Nada se ha probado en AWS: es una propuesta a futuro, sin fecha.

## Anexo G. Un cuarto motor: OpenSearch

La otra opción gestionada habitual en AWS para vectores es Amazon OpenSearch Service. El protocolo se repitió en OpenSearch 3.9.0 (HNSW de faiss, mismos parámetros y vectores), en Docker en el mismo equipo. La híbrida integrada se hace en una sola petición: una consulta BM25 y k-NN con una tubería de búsqueda que fusiona con RRF.

| Configuración (nDCG@10) | Densa | Aplicación | Integrada en OpenSearch | Integrada en Qdrant |
|---|---|---|---|---|
| OpenAI · `titulo` | 0,580 | 0,619 | 0,637 | 0,648 |
| OpenAI · `completo` | 0,625 | 0,662 | 0,651 | 0,650 |
| local · `titulo` | 0,540 | 0,633 | 0,666 | 0,654 |
| local · `completo` | 0,526 | 0,581 | 0,619 | 0,645 |

| Aspecto (misma sesión) | Qdrant | Chroma | PostgreSQL | OpenSearch |
|---|---|---|---|---|
| Búsqueda densa, p50 | 31–37 ms | 271–294 ms | 16–18 ms | 18–21 ms |
| Imagen del servidor | 286 MB | 826 MB | 1,59 GB | 2,88 GB |

- **Calidad.** La densa es idéntica a la de los otros tres, y la integrada queda cerca de la de Qdrant. Los eventos se ven sin fallos.
- **Latencia.** Cerca de PostgreSQL y por debajo de Qdrant, con menos dispersión (p95 de 25 a 30 ms).
- **Filtro de marca.** Va dentro de la consulta k-NN: en los 16 casos probados devuelve los mismos 10 resultados que la búsqueda exacta, sin ningún ajuste.
- **Coste de operación.** Es el más pesado: unos 3,2 GiB de memoria y la imagen mayor.

**Decisión.** No cambia la recomendación. OpenSearch es una alternativa viable, sobre todo si ya se usa para la búsqueda de texto. Nada se ha probado en AWS: es una propuesta a futuro, sin fecha.

## Anexo H. Optimización del BM25 en la aplicación

La híbrida con el BM25 en la aplicación tarda casi el doble que la integrada y construye su índice en cada proceso (anexo D). Se midió dónde se va ese tiempo y cuánto quita cada optimización, **con una condición: el mismo top-10, en el mismo orden, en las 24 consultas**. Todas las variantes la cumplen. Las variantes viven en un script de medición; la aplicación no cambia.

**Dónde se va el tiempo** (Qdrant, OpenAI · `completo`, mediana): búsqueda densa de 50 candidatos, 38 ms; calcular qué productos pasan el filtro, 3,5 ms; BM25, 23 ms (p95 de 98 ms); fusión, 0,2 ms.

| Latencia p50 / p95 (ms) | Qdrant · `completo` | Qdrant · `titulo` | Chroma · `completo` |
|---|---|---|---|
| Densa sola | 35 / 62 | 37 / 67 | 276 / 415 |
| **Híbrida de la aplicación, sin optimizar** | **75 / 150** | **59 / 123** | **322 / 489** |
| Índice leído de disco | 69 / 142 | 56 / 106 | 310 / 498 |
| Filtros precalculados | 67 / 153 | 50 / 109 | 313 / 501 |
| Densa y BM25 en paralelo | 70 / 150 | 60 / 110 | 317 / 502 |
| Índice incremental | 66 / 162 | 56 / 111 | 308 / 485 |
| Incremental, paralelo y filtros | 65 / 139 | 53 / 110 | 309 / 490 |
| Híbrida integrada en Qdrant | 34 / 62 | 36 / 66 | — |

*480 mediciones por variante. El ruido es de unos 6 ms: el índice leído de disco consulta con el mismo código que la híbrida sin optimizar y sale algo más rápido. La integrada usa otro BM25 (con raíz de palabras) y no devuelve el mismo ranking.*

| Arranque y actualización (Qdrant · `completo`) | Sin optimizar | Optimizado |
|---|---|---|
| Primera consulta de un proceso nuevo | 8,7 s (leer y construir) | 1,4 s (cargar el índice guardado) |
| Después de un alta o un cambio | unos 9 s (reconstruir) | 0,9 ms (actualizar un documento) |

- **Por consulta se gana poco:** lo mejor recupera unos 10 de los 40 ms que se añaden a la densa. En Chroma no cambia nada apreciable, porque manda la búsqueda densa.
- **En el arranque y en las actualizaciones se gana mucho.** El índice ocupa 223 MB en memoria y 51 MB en disco (43 MB y 11 MB con `titulo`).
- **No está en la aplicación.** Haría falta saber cuándo caduca el índice guardado (el recuento no basta, porque una actualización no lo cambia) y avisar a los demás procesos de cada escritura.

**Decisión.** No cambia la recomendación: la híbrida integrada no necesita nada de esto. Si hubiera que quedarse con el BM25 en la aplicación, compensa guardar el índice y actualizarlo por documento.

## Anexo I. Cómo crecen los tiempos con el catálogo

Se midió la búsqueda con 1.500, 15.000 y 150.000 productos en los cuatro motores, con OpenAI · `completo`. Los 150.000 son el catálogo y 9 copias con el vector perturbado: **datos artificiales, para medir tiempos, no calidad**. La aplicación no cambia.

![Latencia por motor y tamaño del catálogo](../docs/img/escala_latencia.png)

| Latencia p50 (ms), de 15.000 a 150.000 | Qdrant | Chroma | OpenSearch | PostgreSQL |
|---|---|---|---|---|
| Densa sola | 33 → 61 | 300 → 1.526 | 22 → 27 | 17 → 95 |
| Híbrida en la aplicación, sin optimizar | 68 → 338 | 339 → 1.834 | 57 → 274 | 44 → 363 |
| Híbrida en la aplicación, optimizada | 66 → 336 | 344 → 1.714 | 68 → 233 | 35 → 299 |
| **Híbrida integrada** | **35 → 60** | — | **35 → 48** | **49 → 156** |

- **La integrada crece mucho menos.** La híbrida de la aplicación multiplica su latencia por cinco en Qdrant, y optimizarla (índice incremental, paralelo y filtros) no lo arregla.
- **La aplicación además tarda en arrancar.** Con 150.000 productos, cada proceso necesita de 64 a 81 s para construir su índice BM25, que ocupa 2,1 GB (de 12 a 14 s si se carga guardado de disco).
- **Con vocabulario creciente** (316.680 palabras en lugar de 86.534, según la ley de Heaps) las conclusiones son las mismas.
- **Con filtro de marca** la búsqueda no se encarece en ningún motor, y el índice vectorial conserva una fidelidad de 1,000 frente a la búsqueda exacta (0,999 en un solo caso, OpenSearch con 15.000).

**Decisión.** No cambia la recomendación. Si el catálogo creciera y la latencia pesara más que la memoria, habría que volver a comparar con OpenSearch: algo más rápido a 150.000, con 4,6 GiB de memoria frente a 1,4 de Qdrant.

*Los 150.000 se midieron una sola vez, en un equipo de 16 GB con la memoria justa. Entre dos pasadas de los tamaños pequeños, las medianas varían hasta un 21 %.*
