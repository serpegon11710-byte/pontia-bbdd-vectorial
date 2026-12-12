# Instalar PostgreSQL

PostgreSQL es el tercer motor de la comparación (entrega 11), con las extensiones pgvector (vectores e índice HNSW) y pg_search (BM25 de ParadeDB). Su análisis está en [Análisis por motor](../analisis/por-motor.md#postgresql).

## Con Docker (la forma usada en la práctica)

Lo que hace falta: Docker. El servicio `postgres` está declarado en `docker-compose.yml`:

| Dato | Valor |
|---|---|
| Imagen | `paradedb/paradedb:0.28.0-pg17` (PostgreSQL 17 con pgvector y pg_search) |
| Contenedor | `aurum-postgres` |
| Puerto | 5432, solo en `127.0.0.1` |
| Usuario, contraseña y base | `aurum` (solo para este servidor local) |
| Datos | Volumen `aurum_postgres_datos` |
| Memoria compartida | `shm_size: 1g`: con los 64 MB por defecto de Docker no se puede construir el índice HNSW |

```bash
docker compose up -d postgres                                # solo PostgreSQL
docker exec aurum-postgres pg_isready -U aurum -d aurum      # responde si el servidor está listo
docker compose down                                          # parar; con -v se borra también el volumen
```

## Cómo lo encuentra la aplicación

| Desde | Dirección | Dónde se fija |
|---|---|---|
| El equipo | `postgresql://aurum:aurum@localhost:5432/aurum` | `[postgres] url` de `config.toml` |
| El contenedor de la aplicación | `postgresql://aurum:aurum@postgres:5432/aurum` | Variable `POSTGRES_URL` en `docker-compose.yml` |

Para usarlo: `--motor postgres` en cada orden, o `AURUM_MOTOR=postgres` (ver [prioridad](README.md#prioridad)). La configuración recomendada (`[hibrido] bm25 = "motor"`) funciona con pg_search.

Las extensiones `vector`, `unaccent` y `pg_search` y la configuración de texto se crean solas en la primera conexión.

## Sin pg_search o sin Docker

Con `[postgres] pg_search = false`, el motor usa solo pgvector y la búsqueda de texto de PostgreSQL (`bm25 = "tsvector"` o `"aplicacion"`), como en un PostgreSQL que no lo ofrezca. Un servidor propio o gestionado con pgvector 0.8 o posterior debería servir, apuntando `POSTGRES_URL`. No se ha probado fuera de la imagen de Docker.
