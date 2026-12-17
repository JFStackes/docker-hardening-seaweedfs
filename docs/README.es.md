# SeaweedFS con Docker Hardened Images

[English documentation](../README.md) · [Almacenamiento, S3, replicación y operación](deploy/README.md) · [Licencias](deploy/README.md#licencias-y-redistribucion)

Despliegue reutilizable de SeaweedFS 4.58 sobre Debian 13 mediante Docker Compose. Master, servidor de volúmenes, filer y pasarela S3 usan la misma [imagen endurecida de Docker fijada por digest](https://hub.docker.com/hardened-images/catalog/dhi/seaweedfs/images/seaweedfs%2Fdebian-13%2F4/sha256-9921bc8e3f8d5ec259c2f4b008a9cc8b68bd7a72938b06b88d0e7dd804491d54/specifications). El despliegue base usa un servidor de volúmenes, política `000` y almacenamiento gestionado por Docker separado para el master, LevelDB2 del filer y los datos. Solo se publica S3, por defecto en `http://127.0.0.1:8333`.

## Puesta en marcha

Necesitas Docker Engine 28 o posterior, Docker Compose v2 o posterior y contenedores Linux. La inicialización y la comprobación previa usan Python 3.8 o posterior en el host. La inicialización necesita `setfacl` del paquete `acl` si el lector del contenedor y el propietario del archivo tienen UID distintos en el host. Usa un sistema de archivos Linux, también si operas desde Windows con WSL.

Ejecuta desde la raíz del proyecto:

```sh
cp .env.example .env
python3 scripts/configure.py init
docker login dhi.io
docker compose pull
./deploy.sh start
curl --fail http://127.0.0.1:8333/readyz
```

Copia `.env.example` únicamente en la primera instalación. La inicialización crea `config/s3.json` con una clave administrativa generada y conserva cualquier archivo existente. Crea los buckets explícitamente desde el cliente S3. En PowerShell usa `Copy-Item .env.example .env`, `./deploy.ps1 start` y `curl.exe` si está disponible. El [manual](deploy/README.md) cubre los permisos con user namespaces y SELinux, las identidades limitadas por bucket, la supervisión, los discos externos y los proxies.

## Ampliación

- Añade `compose.volume-2.yml` junto a `docker-compose.yml` en `COMPOSE_FILE` para incorporar otro servidor con almacenamiento propio. Con `SEAWEEDFS_REPLICATION=001` se guardan dos copias en el mismo rack. Dos contenedores en un mismo host comparten ese dominio de fallo.
- Añade `compose.storage.yml` para utilizar un directorio local, un disco dedicado o un sistema de archivos montado sobre iSCSI. Si usas un montaje dedicado, prepara un subdirectorio en ese sistema de archivos y deja vacío el punto de montaje subyacente. La comprobación previa valida el montaje declarado y Docker rechaza el arranque si el subdirectorio falta.
- Las instalaciones all-in-one requieren una migración explícita. Consulta [migración y copias](deploy/README.md#migracion-y-copias-de-seguridad) antes de arrancar sobre un proyecto existente.

## Decisión de despliegue · 2026-12-17

El [Compose oficial de SeaweedFS 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/docker/seaweedfs-compose.yml) establece los límites de los servicios y los parámetros de conexión. El proyecto reutiliza esos comandos, el digest DHI y los scripts de despliegue. Usa redes y volúmenes de Compose, comprobaciones en el host con la biblioteca estándar de Python y diagnósticos del CLI de SeaweedFS. La definición de DHI indica Apache-2.0 y UID/GID 65532. Revisa el contrato de la imagen y la recuperación al cambiar el digest o la topología de metadatos.
