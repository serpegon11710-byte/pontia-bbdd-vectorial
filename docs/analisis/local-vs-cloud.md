# Modelo local frente a cloud

Dos proveedores de embeddings con el mismo protocolo, los mismos datos y el mismo índice:

| | Cloud | Local |
|---|---|---|
| Modelo | OpenAI `text-embedding-3-small` | `intfloat/multilingual-e5-small` |
| Instalación | Clave `OPENAI_API_KEY` ([variables de entorno](../instalacion/README.md#variables-de-entorno)) | [Instalar el modelo local](../instalacion/modelo-local.md) |

## Calidad

| Representación | OpenAI nDCG@10 | Local nDCG@10 | OpenAI MRR@10 | Local MRR@10 |
|---|---|---|---|---|
| `titulo` | 0,580 | 0,540 | 0,875 | 0,646 |
| `completo` | **0,625** | 0,526 | 0,875 | 0,719 |

(Resto de métricas en la [tabla de resultados](README.md#calidad-de-la-búsqueda).)

- **OpenAI · `completo` es la mejor configuración densa en las tres métricas** y la única que supera con claridad a BM25 (+0,073 de nDCG).
- **El modelo local no supera a BM25 de forma consistente.** Con `titulo` gana por 0,010 de nDCG, pero pierde en MRR (0,646 frente a 0,828): coloca peor el primer resultado relevante. Con `completo` queda por debajo.
- **Con la búsqueda híbrida, el modelo local se recupera:** local · `titulo` híbrido llega a 0,644, por encima del denso de OpenAI · `completo` ([Por parámetro](por-parametro.md#búsqueda-híbrida)).

### Por qué `completo` empeora con el modelo local

Con OpenAI, `completo` mejora a `titulo`; con e5-small lo empeora, y la caída se concentra en una consulta: «estantes sin taladro habitacion» pasa de 0,409 a 0,095. Su top-10 son 8 productos ajenos, casi todos libros, discos y películas con textos de 7 a 17 tokens y «sin» en el título («La buena cocina sin sal», «Máscaras sin nombre»). Los 30 Exact juzgados tienen textos de 275 a 769 tokens. OpenAI, con los mismos textos, coloca 8 Exact en el top-10.

Longitud de los textos con el tokenizador de e5-small (límite 512):

| Representación | Mediana | p90 | Máximo | Textos cortados |
|---|---|---|---|---|
| `titulo` | 43 | 67 | 184 | 0 % |
| `completo` | 243 | 703 | 1.270 | 24,3 % |

Con el índice descartado (fidelidad 1,000), la causa es la representación:

1. **Asimetría de longitud:** una consulta corta se parece más a un texto corto que a uno largo cuyo vector promedia muchos temas. Las fichas mínimas salen favorecidas.
2. **Peso de «sin»:** el modelo pequeño se agarra a la coincidencia «sin + sustantivo» en lugar de a la intención.
3. **El corte a 512 tokens agrava**, pero no lo explica solo: también desaparecen Exact de menos de 512 tokens.

OpenAI admite 8.191 tokens por texto, así que no corta ninguno, y su modelo, mayor, resiste mejor la dilución.

## Coste y operación

| Aspecto | OpenAI | Local |
|---|---|---|
| Dimensión | 1.536 | 384 (4 veces menos memoria por vector) |
| Longitud máxima | 8.191 tokens | 512 tokens |
| Embeddings del catálogo, `titulo` | 174 s | 13 min en CPU |
| Embeddings del catálogo, `completo` | 230 s | 63 min en CPU |
| Coste por uso | De pago por token; con la caché, cada texto se paga una vez | Ninguno |
| Dependencia externa | API de OpenAI: clave, red y disponibilidad | Ninguna tras descargar el modelo (~470 MB) |
| Búsqueda en Qdrant (p50) | 31,8–34,0 ms | 30,1–31,7 ms |

La latencia de búsqueda es la del motor con el vector ya calculado; no incluye codificar la consulta, que con OpenAI es una llamada a la API y con el modelo local un cálculo en CPU.

## Duplicados

| Representación | Umbral OpenAI | Umbral local |
|---|---|---|
| `titulo` | 0,8095 | 0,9431 |
| `completo` | 0,7352 | 0,9111 |

Los dos modelos separan bien duplicados y no duplicados en desarrollo, pero **los umbrales no son trasladables**: e5-small concentra los scores en valores altos y OpenAI los reparte más. Cada modelo necesita su propia calibración, que `duplicados` hace en cada ejecución.

## Resultado

OpenAI · `completo` es la mejor opción densa, y su coste queda acotado por la caché. Para quien no pueda depender de un proveedor externo, la alternativa es el modelo local con `titulo`. Frente a `completo`:
- su calidad es comparable (diferencias no concluyentes);
- sus embeddings son unas 5 veces más rápidos;
- no corta textos.

Con la búsqueda densa sola apenas supera a BM25.

**Con la búsqueda híbrida integrada, la diferencia entre los dos modelos casi desaparece.** El modelo local con `titulo` sube de 0,540 a 0,654 de nDCG, y OpenAI · `completo`, de 0,625 a 0,650 ([Por parámetro](por-parametro.md#búsqueda-híbrida)). El BM25 de Qdrant compensa lo que el modelo pequeño no capta. Un modelo local mayor de la misma familia sería el siguiente experimento razonable.
