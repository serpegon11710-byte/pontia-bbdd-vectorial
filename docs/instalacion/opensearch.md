# Instalar OpenSearch

OpenSearch es el cuarto motor de la comparación (entrega 12), con los plugins k-NN (vectores e índice HNSW) y neural-search (fusión de la búsqueda híbrida). Su análisis está en [Análisis por motor](../analisis/por-motor.md#opensearch).

## Con Docker (la forma usada en la práctica)

Lo que hace falta: Docker, con memoria suficiente para una máquina de Java (el servicio reserva 2 GB de montón y, con los datos cargados, usa unos 3,2 GB en total). La imagen ocupa 2,9 GB. El servicio `opensearch` está declarado en `docker-compose.yml`:

| Dato | Valor |
|---|---|
| Imagen | `opensearchproject/opensearch:3.9.0` |
| Contenedor | `aurum-opensearch` |
| Puerto | 9200, solo en `127.0.0.1` |
| Seguridad | Desactivada (`DISABLE_SECURITY_PLUGIN=true`): sin usuario ni cifrado, solo para este servidor local |
| Nodos | Uno (`discovery.type=single-node`) |
| Datos | Volumen `aurum_opensearch_datos` |

```bash
docker compose up -d opensearch                     # solo OpenSearch; tarda en arrancar alrededor de un minuto
curl http://localhost:9200/_cluster/health          # responde cuando está listo
docker compose down                                 # parar; con -v se borra también el volumen
```

En Linux, OpenSearch puede exigir `vm.max_map_count=262144` en el equipo anfitrión ([requisitos de la documentación oficial](https://docs.opensearch.org/latest/install-and-configure/install-opensearch/docker/)).

## Cómo lo encuentra la aplicación

| Desde | Dirección | Dónde se fija |
|---|---|---|
| El equipo | `http://localhost:9200` | `[opensearch] url` de `config.toml` |
| El contenedor de la aplicación | `http://opensearch:9200` | Variable `OPENSEARCH_URL` en `docker-compose.yml` |

Para usarlo: `--motor opensearch` en cada orden, o `AURUM_MOTOR=opensearch` (ver [prioridad](README.md#prioridad)). La configuración recomendada (`[hibrido] bm25 = "motor"`) funciona.

El índice de cada colección, su analizador de texto y la tubería de búsqueda de la híbrida se crean solos.

## Sin Docker

Un servidor propio o gestionado necesitaría que se le pasaran credenciales y cifrado, y la aplicación no los configura: solo se ha probado el servidor local de Docker.
