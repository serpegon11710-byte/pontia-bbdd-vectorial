# Generación y publicación de la imagen

Proceso para construir la imagen de la aplicación y publicarla en el registro de contenedores de GitHub (`ghcr.io`), de modo que pueda descargarse sin construirla. Corresponde a la entrega 3.

## Imagen publicada

| Dato | Valor |
|---|---|
| Nombre | `ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial` |
| Etiquetas | `cpu` y `latest` (la misma imagen) |
| Contenido | El de la entrega 2: código de `aurum/`, `scripts/`, `config.toml` y dependencias con `torch` para CPU |
| Tamaño | 2,24 GB descomprimida |
| Visibilidad | Pública: se descarga sin iniciar sesión |

La etiqueta `cpu` nombra la variante de `torch` que lleva la imagen, igual que el resto de etiquetas que pudieran añadirse (por ejemplo, una variante con GPU). `latest` apunta a la variante por defecto.

## Construcción con anotaciones OCI

La imagen se construye con el mismo `Dockerfile` de la entrega 2, añadiendo las etiquetas de `ghcr.io` y tres anotaciones OCI:

```bash
docker build \
  -t ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu \
  -t ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:latest \
  -t aurum:cpu \
  --label "org.opencontainers.image.source=https://github.com/serpegon11710-byte/pontia-bbdd-vectorial" \
  --label "org.opencontainers.image.description=Aurum Market: busqueda semantica y duplicados sobre Qdrant (aplicacion, torch CPU)" \
  --label "org.opencontainers.image.licenses=" \
  .
```

- `org.opencontainers.image.source` enlaza el paquete con el repositorio: GitHub lo muestra en la página del repositorio y le aplica su visibilidad.
- La etiqueta `aurum:cpu` es la que usa `docker-compose.yml`. Así, la imagen construida en el modo 2 y la descargada en el modo 3 son intercambiables.
- Se comprobó que la imagen se construyó exactamente con el código del commit de la entrega 2: los ficheros que entran en ella (lista blanca de `.dockerignore`) tienen el mismo hash que en ese commit.

## Publicación

```bash
gh auth refresh -s write:packages          # una vez: permiso para publicar paquetes
gh auth token | docker login ghcr.io -u serpegon11710-byte --password-stdin   # desde Windows PowerShell 5.1, ver «Incidencias»
docker push ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu
docker push ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:latest
```

Después, en la página del paquete (*Package settings* → *Change visibility*), se cambia a **Public**: GitHub crea los paquetes nuevos como privados y su API no permite cambiar la visibilidad.

## Uso

```bash
docker pull ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu
docker tag ghcr.io/serpegon11710-byte/pontia-bbdd-vectorial:cpu aurum:cpu
```

Con la etiqueta `aurum:cpu`, las órdenes del modo 2 (`docker compose run --rm app …`) usan la imagen descargada y no construyen nada: `docker compose` solo construye si la imagen no existe.

## Pruebas (2026-12-10)

| Prueba | Resultado |
|---|---|
| Subida de `cpu` y `latest` | Correcta; las dos apuntan a la misma imagen |
| Visibilidad del paquete (API de GitHub) | `public` |
| Lectura del manifiesto sin credenciales (`docker --config <carpeta vacía> manifest inspect`) | Correcta: índice OCI con la plataforma `linux/amd64` |
| Descarga sin credenciales (`docker --config <carpeta vacía> pull`) | Correcta: se descarga la imagen subida. Las capas ya estaban en el equipo, así que no se volvieron a transferir: se comprueba el acceso anónimo, no la velocidad de descarga |
| Ejecución de la imagen descargada (`docker run --rm …:latest`) | Muestra la ayuda de `python -m aurum` |

Las pruebas funcionales del contenedor (ingesta, búsqueda, selección de proveedor) son las de la entrega 2, en [Integrar torch en Docker](entrega-02-torch-en-docker.md): la imagen publicada es la misma.

## Actualización con la entrega 6 (2026-12-11)

La imagen de la entrega 3 no llevaba el cliente de Chroma: con ella solo funcionaba Qdrant. Se reconstruyó con el código del commit de la entrega 6 y se publicó con las mismas etiquetas, `cpu` y `latest`, que ahora apuntan a la imagen nueva. El código se extrajo del commit con `git archive`, de modo que en la imagen no puede entrar nada que no esté versionado. La descripción menciona los dos motores.

La imagen identifica su código con la anotación OCI `org.opencontainers.image.version=entrega-6-hibrida`, el nombre de la etiqueta de Git de la entrega, que es también el título del commit. No usa `org.opencontainers.image.revision` (el hash del commit): si el commit de la entrega se corrige con un amend y la etiqueta se mueve, el hash anterior deja de estar en el historial, pero la etiqueta sigue apuntando al código de la entrega.

`scripts/grafica_hibrida.py`, nuevo en la entrega 6, se excluyó de la imagen en `.dockerignore`, igual que `scripts/graficas_comparativa.py`: los dos dibujan gráficas con matplotlib, que no está en la imagen, y se ejecutan fuera del contenedor con `uv run --with matplotlib`.

| Prueba | Resultado |
|---|---|
| Versión de la imagen (`org.opencontainers.image.version`) | `entrega-6-hibrida` |
| Paquetes dentro de la imagen (`docker run --entrypoint python …`) | `chromadb` 1.5.9, `qdrant_client`, `torch` 2.15.0+cpu y el módulo `aurum.hibrido` |
| Scripts de gráficas en la imagen | No están: ni `scripts/grafica_hibrida.py` ni `scripts/graficas_comparativa.py` |
| Ayuda de la aplicación | Incluye la orden `hibrido` |
| `docker compose run --rm app buscar "lentejas sin gluten" --motor qdrant` y `--motor chroma` | Los mismos 3 primeros resultados y scores en los dos motores |
| Subida de `cpu` y `latest` | Correcta: las dos con el mismo digest |
| Manifiesto y descarga sin credenciales | Correctos |

Las versiones anteriores (la de la entrega 3 y una primera construcción de la entrega 6, publicada sin la exclusión del script de la gráfica) quedan en el paquete sin etiqueta: `docker pull …:cpu` y `…:latest` descargan la nueva.

## Incidencias

### El inicio de sesión en `ghcr.io` falla desde PowerShell 5.1

**A quién afectó.** A la publicación de esta imagen (2026-12-10), hecha desde Windows con Windows PowerShell 5.1. No afecta a quien descarga la imagen: es pública y no necesita iniciar sesión.

**Qué pasó.** `gh auth token | docker login ghcr.io -u … --password-stdin`, lanzado desde Windows PowerShell 5.1, terminó con `Error response from daemon: Get "https://ghcr.io/v2/": denied: denied`, aunque el token tenía el permiso `write:packages`. La misma orden lanzada desde Bash (Git Bash) dio `Login Succeeded`.

**Causa, comprobada.** Se pasó el token por la misma tubería a un pequeño script que solo cuenta los bytes recibidos y muestra los primeros y los últimos (no el token):

| Desde | Bytes recibidos | Primeros | Últimos |
|---|---|---|---|
| Bash | 41: token (40) y salto de línea | `67 68 6f` (el token) | `0a` (LF) |
| Windows PowerShell 5.1 | 45: marca BOM (3), token (40) y salto de línea de Windows (2) | `ef bb bf` (BOM UTF-8) | `0d 0a` (CRLF) |

PowerShell 5.1 antepone la marca de orden de bytes UTF-8 (BOM) al texto que pasa por la tubería y termina la línea con CRLF. Ese texto alterado es el que recibió `docker login` como contraseña, y `ghcr.io` lo rechazó; con el token sin alterar, desde Bash, lo aceptó.

La marca BOM procede de la codificación de entrada de la consola (`[Console]::InputEncoding`), que en el equipo de la publicación era UTF-8 con preámbulo. Cambiar solo `$OutputEncoding` a UTF-8 sin BOM no la eliminó.

**Cómo se procedió.** El inicio de sesión se hizo desde Bash y la publicación terminó sin más incidencias.

**Solución en PowerShell 5.1, comprobada después.** Cambiar la codificación de entrada de la consola a UTF-8 sin BOM solo durante el inicio de sesión:

```powershell
$anterior = [Console]::InputEncoding
[Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false
try {
    gh auth token | docker login ghcr.io -u serpegon11710-byte --password-stdin
} finally {
    [Console]::InputEncoding = $anterior
}
```

| Comprobación | Resultado |
|---|---|
| Bytes recibidos por la tubería con el cambio | 42: token (40) y CRLF (2); sin la marca BOM |
| `docker login` con el cambio | `Login Succeeded` |
| Codificación de la consola después | La original (UTF-8 con preámbulo): el cambio solo dura esa orden |
