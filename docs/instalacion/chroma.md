# Instalar Chroma

Chroma es el segundo motor de la comparación. Su análisis frente a Qdrant está en [Análisis por motor](../analisis/por-motor.md).

## Con Docker (la forma usada en la práctica)

Lo que hace falta: Docker. La imagen oficial, en versión fijada, está declarada en `docker-compose.yml` (servicio `chroma`):

| Dato | Valor |
|---|---|
| Imagen | `chromadb/chroma:1.5.9` (826 MB según `docker image ls`) |
| Contenedor | `aurum-chroma` |
| Puerto | 8000 (API HTTP) |
| Datos | Volumen `aurum_chroma_datos`, montado en `/data` |

```bash
docker compose up -d chroma                   # solo Chroma (sin argumento, también Qdrant)
curl http://localhost:8000/api/v2/heartbeat   # responde si el servidor está listo
docker compose down                           # parar; con -v se borra también el volumen
```

Se ejecuta como servidor, igual que Qdrant, para que los dos motores se midan en las mismas condiciones (HTTP en el mismo equipo). El modo embebido de Chroma, dentro del proceso de Python, daría latencias no comparables.

## Cómo lo encuentra la aplicación

| Desde | Dirección | Dónde se fija |
|---|---|---|
| El equipo | `http://localhost:8000` | `[chroma] url` de `config.toml` |
| El contenedor de la aplicación | `http://chroma:8000` | Variable `CHROMA_URL` en `docker-compose.yml` |

Para usar Chroma en lugar de Qdrant: `--motor chroma` en cada orden, o `AURUM_MOTOR=chroma` (ver [prioridad](README.md#prioridad)).

Chroma no tiene BM25 integrado. Con la configuración recomendada (`[hibrido] bm25 = "motor"`), las órdenes que usan la búsqueda de `config.toml` (`buscar` y `resultados`) se detienen con un mensaje que lo indica. Para usar Chroma, cambia en `config.toml` `[hibrido] bm25 = "aplicacion"` (híbrida con el BM25 en la aplicación) o `[busqueda] modo = "densa"`. En la orden `buscar` basta con `--bm25 aplicacion` o `--modo densa`.

## Cliente

`chromadb-client`, en la misma versión que el servidor (1.5.9), es una dependencia del proyecto. Es el cliente HTTP ligero: no instala el motor embebido ni sus dependencias.

## Sin Docker

El paquete completo `chromadb` incluye el servidor, que puede lanzarse desde Python. No se ha probado en esta práctica. Para usarlo, basta con que la aplicación lo alcance en la dirección de `CHROMA_URL`, con la misma versión que el cliente.
