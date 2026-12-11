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
    A --> Q[("Qdrant 1.20.3<br/>HNSW coseno<br/>índices de payload")]
    B["busqueda.py<br/>ANN + filtro de marca<br/>búsqueda exacta"] --> Q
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
| Payload | Índices sobre `brand`, `product_id` y `active` | El filtro de marca se ejecuta en la base de datos durante la búsqueda |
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
- **Búsqueda híbrida BM25 + vectores** (anexo D). La fusión de los dos rankings mejora a la densa y a BM25 en las cuatro configuraciones. Todavía no es la búsqueda del sistema.

## 11. Decisión recomendada para Aurum Market

**Configuración final: OpenAI `text-embedding-3-small` con la representación `completo`, Qdrant con HNSW coseno (`m = 16`, `hnsw_ef = 128`) y la regla de duplicados `score_lexico` con umbral 0,7352.** Es la mejor en las tres métricas de ranking, la única que supera a BM25 de forma consistente y la que mejor resuelve los duplicados en desarrollo. El coste de la API es pequeño y la caché evita repetirlo. Es la configuración de `config.toml` que genera los ficheros oficiales de `resultados/`.

**Alternativa sin coste ni clave:** e5-small con `titulo`, si la dependencia de un proveedor externo no es aceptable; asumiendo que su calidad apenas supera a BM25. Antes de adoptarla convendría probar un modelo local mayor de la misma familia.

**Por qué no la búsqueda híbrida, aunque mide mejor** (anexo D). Su BM25 se calcula en Python sobre el CSV del catálogo inicial: no ve los eventos, así que podría devolver productos dados de baja; no aplica los filtros de marca y de productos activos; y la aplicación no la usa al buscar ni al generar los resultados. No cumple el contrato del sistema. Para adoptarla, los dos rankings tienen que ver el mismo estado del catálogo y aplicar los mismos filtros (por ejemplo, con el índice léxico dentro del motor), y conviene confirmar la mejora con más consultas juzgadas. Esa adaptación está prevista en la entrega 8 del repositorio, que pasará a recomendarla.

El `config.toml` de esta configuración, que es el que trae el repositorio, está transcrito en el anexo B, y cómo ejecutarla, en el anexo A.

## 12. Qué cambiaría al crecer el catálogo

- **Índice y memoria.** Con 15.000 vectores, HNSW no pierde precisión; con millones, sí. Habría que vigilar la fidelidad frente a búsqueda exacta sobre una muestra fija y ajustar `hnsw_ef` y `m` con esa medida. Para contener la memoria (1.536 dimensiones × 4 bytes ≈ 6 KB por vector), cuantización escalar a int8 con re-puntuación, vectores en disco o un modelo de menor dimensión.
- **Ingesta y cambios.** Pasar de recargas completas a un flujo incremental de eventos, que ya es idempotente por `record_id`. Para cambiar de modelo, construir una colección nueva en paralelo y conmutar con un alias de Qdrant, sin cortar el servicio.
- **Coste de los embeddings.** Recalcular millones de fichas con una API tiene un coste real: la caché por texto y la codificación por lotes pasan a ser imprescindibles, y un modelo local en GPU puede salir más barato.
- **Evaluación.** Ocho consultas no bastan para decidir entre configuraciones parecidas. Con más tráfico, ampliar el conjunto de juicios (también para las altas nuevas, que hoy no tienen) y recalibrar periódicamente el umbral de duplicados, porque la distribución de scores cambia con el catálogo.
- **Filtros.** Mantener índices de payload sobre los campos filtrables y, si los filtros se vuelven muy selectivos, comprobar que el HNSW filtrado sigue encontrando suficientes candidatos.

## 13. Limitaciones

- Ocho consultas de desarrollo y juicios incompletos (entre el 52 % y el 61 % del top-10 tiene juicio): las métricas infravaloran a todos los sistemas y las diferencias pequeñas no son concluyentes.
- La latencia medida es la del motor, consultado desde Python por HTTP en el mismo equipo; no incluye codificar la consulta (llamada a la API o cálculo en CPU).
- La regla léxica de duplicados mejora un único caso de desarrollo.
- Todo se ejecutó en un único equipo; los tiempos describen esta ejecución.

## Anexo A. Cómo ejecutar el sistema

La forma más práctica es la imagen publicada de la aplicación, que lleva el código y sus dependencias (con `torch` para CPU). Solo hace falta Docker y una clave de OpenAI.

```bash
git clone https://github.com/serpegon11710-byte/pontia-bbdd-vectorial.git
cd pontia-bbdd-vectorial
# copiar la carpeta de datos de la actividad en datos/
cp .env_template .env                 # y escribir OPENAI_API_KEY

docker pull ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu
docker tag ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu aurum:cpu
docker compose up -d                  # Qdrant y Chroma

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
- **Qué produce.** En `resultados/`: `resultados_busqueda.csv` (top-10 de cada consulta de evaluación), `resultados_duplicados.csv` (decisión, producto y score de cada alta de evaluación), `consultas_filtradas.json` y `metricas_desarrollo.json`.

La aplicación también puede construirse a partir del `Dockerfile` o ejecutarse en el equipo con Python 3.13 y uv. Las pruebas automáticas (71, con `pytest`) cubren identificadores, lotes, filtros, mutaciones, formato de resultados, colección vacía y limpieza en los dos motores, las variables de configuración, la fusión RRF y la coherencia de la documentación (enlaces y transcripción de `config.toml`); se ejecutan en GitHub Actions en cada push, una vez con cada motor seleccionado. El repositorio no contiene claves, datos del docente ni volúmenes de los motores.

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

[busqueda]
top_k = 10

[hibrido]
k_rrf = 60
barrido_k = [10, 30, 60, 100]
candidatos = 50

[duplicados]
regla = "score_lexico"
delta_lexico = 0.03
```

### Comentarios a la configuración

- **Lo que decide la configuración:** `[embeddings] proveedor` (OpenAI), `[representacion] final` (`completo`), `[motor] por_defecto` (Qdrant), los parámetros de HNSW y `[duplicados] regla` (`score_lexico`).
- **`[representacion] comparadas`** son las representaciones que se ingieren y evalúan para la comparación; los ficheros de resultados se generan con la `final`.
- **El umbral de duplicados no está en el fichero:** se calibra con las altas de desarrollo en cada ejecución (0,7352 con los datos de la actividad).
- **`indexing_threshold_kb`** es el tamaño a partir del cual Qdrant construye el HNSW, y se aplica a cada segmento (sección 3).
- **`[chroma]`** repite los parámetros de HNSW de Qdrant para que la comparación sea del motor, y **`[hibrido]`** solo lo usa la evaluación de la búsqueda híbrida (anexo D).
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

El BM25 y el denso fallan en consultas distintas. En «estantes sin taladro habitacion», con el modelo local y `completo`, no comparten ningún producto del top-10: el denso da nDCG 0,095 y el BM25 0,697. Se fusionaron los dos rankings con Reciprocal Rank Fusion (RRF): cada producto suma `1 / (60 + posición)` en cada ranking, con los 50 primeros de cada uno. RRF solo usa posiciones, así que no hace falta normalizar ni ponderar puntuaciones de escalas distintas, algo que con 8 consultas no se podría ajustar.

| Configuración | BM25 | Denso | Híbrido |
|---|---|---|---|
| OpenAI · `titulo` | 0,530 | 0,580 | **0,619** |
| OpenAI · `completo` | 0,552 | 0,625 | **0,662** |
| local · `titulo` | 0,530 | 0,540 | **0,644** |
| local · `completo` | 0,552 | 0,526 | **0,585** |

![nDCG@10 de BM25, denso e híbrido por configuración](../docs/img/comparativa_hibrida.png)

La fusión mejora a los dos sistemas en las 4 combinaciones, en nDCG y en Recall, y con cualquier `k` del barrido (10, 30, 60 y 100). La mayor ganancia es la del modelo local con `titulo`: con la fusión supera al denso de OpenAI. El coste extra es el del BM25 en Python, de unos 20 a 50 ms por consulta; la fusión no cuesta nada medible.

Al evaluarla apareció un hallazgo de método: las colecciones guardaban el estado posterior a los eventos. Los productos nuevos, sin juicio de relevancia, entraban en el top-10 y rebajaban el nDCG del denso de 0,625 a 0,535. La evaluación se repitió en el orden del protocolo: catálogo inicial, evaluación y después eventos. Así el denso coincide exactamente con la sección 5.
