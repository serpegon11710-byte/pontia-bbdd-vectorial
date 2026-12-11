# Instalar Qdrant

Qdrant es el motor de la configuración recomendada. Su análisis frente a Chroma está en [Análisis por motor](../analisis/por-motor.md).

## Con Docker (la forma usada en la práctica)

Lo que hace falta: Docker. La imagen oficial, en versión fijada, está declarada en `docker-compose.yml` (servicio `qdrant`):

| Dato | Valor |
|---|---|
| Imagen | `qdrant/qdrant:v1.20.3` (286 MB según `docker image ls`) |
| Contenedor | `aurum-qdrant` |
| Puertos | 6333 (API REST, la que usa la aplicación) y 6334 (gRPC) |
| Datos | Volumen `aurum_qdrant_datos`, montado en `/qdrant/storage` |

```bash
docker compose up -d qdrant         # solo Qdrant (sin argumento, también Chroma)
curl http://localhost:6333/         # responde con la versión
docker compose down                 # parar; con -v se borra también el volumen
```

Docker descarga la imagen la primera vez. El panel web de Qdrant queda en `http://localhost:6333/dashboard`.

## Cómo lo encuentra la aplicación

| Desde | Dirección | Dónde se fija |
|---|---|---|
| El equipo | `http://localhost:6333` | `[qdrant] url` de `config.toml` |
| El contenedor de la aplicación | `http://qdrant:6333` | Variable `QDRANT_URL` en `docker-compose.yml` |

Si Qdrant está en otra máquina o en otro puerto, basta con fijar `QDRANT_URL`.

## Cliente

El SDK nativo `qdrant-client` es una dependencia del proyecto: se instala con el resto (ver [Instalación](README.md)).

## Sin Docker

Qdrant también se distribuye como binario y como servicio gestionado (Qdrant Cloud). No se ha probado en esta práctica. Para usarlo, basta con que la aplicación lo alcance en la dirección de `QDRANT_URL`, con una versión compatible con el cliente (`qdrant-client`, fijado en `uv.lock`).
