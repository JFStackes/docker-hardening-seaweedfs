# SeaweedFS con Docker Hardened Images

[English documentation](../README.md) · [Almacenamiento, S3, replicación y operación](deploy/README.md) · [Licencias](deploy/README.md#licencias-y-redistribucion)

Despliegue reutilizable de SeaweedFS 4.58 sobre Debian 13 mediante Docker Compose. Master, servidor de volúmenes, filer y pasarela S3 usan la misma [imagen endurecida de Docker fijada por digest](https://hub.docker.com/hardened-images/catalog/dhi/seaweedfs/images/seaweedfs%2Fdebian-13%2F4/sha256-9921bc8e3f8d5ec259c2f4b008a9cc8b68bd7a72938b06b88d0e7dd804491d54/specifications). El despliegue base usa un servidor de volúmenes, política `000` y montajes separados bajo `./storage/`. Publica S3 en `http://127.0.0.1:8333`. El perfil opcional Nginx añade HTTPS en `https://127.0.0.1:443` por defecto.

## Puesta en marcha

Necesitas Docker Engine 28 o posterior, Docker Compose v2 o posterior, contenedores Linux, Python 3.8 o posterior y el paquete `acl` para `setfacl` y `getfacl`. Usa un sistema de archivos Linux, también si operas desde Windows con WSL.

### Sin Nginx

Ejecuta estos comandos desde la raíz del proyecto. Copia `.env.example` solo en la primera instalación.

```sh
cp .env.example .env
./deploy.sh init
./deploy.sh check
./deploy.sh start
curl --fail http://127.0.0.1:8333/readyz
```

`init` prepara el almacenamiento local activo, `config/s3.json` y `config/security.toml`, conservando los datos y claves existentes. Antes de `start`, autentícate en DHI si falta la imagen fijada o [importa las imágenes sin conexión](deploy/README.md#imágenes-sin-conexión). En PowerShell usa `Copy-Item .env.example .env` y las mismas acciones con `./deploy.ps1`. Crea los buckets explícitamente desde un [perfil de AWS CLI](deploy/README.md#s3-e-identidades).

### Con Nginx y HTTPS

Define `COMPOSE_PROFILES=nginx` en `.env` e instala `config/tls/server.crt` y `config/tls/server.key` antes de `init`. Usa un certificado cuyo SAN coincida con el nombre o la IP que utilizarán los clientes. El [manual de TLS](deploy/README.md#https-con-nginx) cubre certificados autofirmados, certificados de CA, confianza con `AWS_CA_BUNDLE` y renovación. Ejecuta `init`, `check` y `start` como en el ejemplo anterior. Para comprobar HTTPS, indica a `curl` el certificado autofirmado de `127.0.0.1`.

```sh
curl --fail --cacert config/tls/server.crt https://127.0.0.1/readyz
```

### Imágenes

El digest de SeaweedFS para `linux/amd64` figura en el catálogo de DHI Community bajo Apache-2.0. Para la primera descarga, autentícate con una cuenta Docker gratuita y un token personal de lectura. El perfil Nginx usa la imagen oficial NGINX Unprivileged sobre Alpine, fijada a la versión estable 1.30.9 y su digest. [Autenticación en DHI](https://docs.docker.com/dhi/how-to/use/) · [Paquete de NGINX](https://github.com/nginx/docker-nginx-unprivileged/pkgs/container/nginx-unprivileged)

```sh
docker login dhi.io
docker compose pull --policy missing
```

`start` usa las imágenes locales y descarga las que falten. La descarga explícita anterior es opcional. Si DHI devuelve `401 Unauthorized`, revisa la autenticación para el digest fijado en el host de despliegue.

## Configuración

| `COMPOSE_PROFILES` | Servicios añadidos al despliegue base |
| --- | --- |
| Vacío (por defecto) | — |
| `volume-2` | Segundo servidor de volúmenes |
| `nginx` | Proxy HTTPS |
| `volume-2,nginx` | Segundo servidor de volúmenes y proxy HTTPS |

- Con `volume-2` activo, define `SEAWEEDFS_REPLICATION=001` para guardar dos copias en el mismo rack. Ambos servidores comparten el dominio de fallo si usan un único host.
- Configura las rutas de almacenamiento y sus puntos de montaje dedicados en `.env`. El [manual](deploy/README.md) explica la protección de montajes y la migración desde instalaciones previas.
- Define `NGINX_BIND` y `NGINX_HTTPS_PORT` para cambiar la escucha HTTPS. Usa `SEAWEEDFS_S3_PORT` para cambiar el puerto HTTP directo.
- El [manual](deploy/README.md#jwt-interno-y-cifrado) explica el alcance del JWT interno y el almacenamiento por defecto sin SSE-S3.

## Decisión de despliegue · 2026-12-17

El [Compose oficial de SeaweedFS 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/docker/seaweedfs-compose.yml) establece los límites de los servicios y los parámetros de conexión. El proyecto reutiliza esos comandos, el digest DHI y los scripts de despliegue. Usa redes y bind mounts de Compose, comprobaciones en el host con la biblioteca estándar de Python y diagnósticos del CLI de SeaweedFS. La definición de DHI indica Apache-2.0 y UID/GID 65532. Revisa el contrato de la imagen y la recuperación al cambiar el digest o la topología de metadatos.
