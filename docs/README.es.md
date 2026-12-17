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

### Descarga de la imagen

El digest fijado corresponde a la variante `runtime` gratuita de DHI Community de SeaweedFS 4.58 sobre Debian 13 para `linux/amd64`. Se publica con las etiquetas `4`, `4.58` y `4.58-debian13`. Su ficha del catálogo muestra `com.docker.dhi.entitlement=public` y `com.docker.dhi.compliance=cis`. Docker publica DHI Community bajo Apache-2.0 sin coste, también para producción. Las variantes FIPS y STIG, la corrección de CVE con SLA, la personalización y el Extended Lifecycle Support requieren una suscripción de pago DHI Select o Enterprise, y este proyecto no usa ninguna. [Suscripciones DHI](https://docs.docker.com/dhi/) · [Planes DHI](https://hub.docker.com/hardened-images/plans)

`dhi.io` rechaza las descargas anónimas con `401 Unauthorized`. Basta con una cuenta Docker gratuita:

1. Crea una cuenta Docker, o usa una existente, y genera en su configuración un token de acceso personal de solo lectura.
2. Inicia sesión en el registro DHI con el token. En instalaciones desatendidas, pásalo por la entrada estándar:

   ```sh
   docker login dhi.io --username <usuario-docker>
   # o bien: printf '%s' "$DHI_TOKEN" | docker login dhi.io --username <usuario-docker> --password-stdin
   ```

3. Ejecuta `docker compose pull`. Compose descarga por digest, así que el cambio de una etiqueta no cambia la imagen.
4. Comprobación opcional: `docker image inspect --format '{{index .Config.Labels "com.docker.dhi.entitlement"}}' dhi.io/seaweedfs@sha256:9921bc8e3f8d5ec259c2f4b008a9cc8b68bd7a72938b06b88d0e7dd804491d54` debe mostrar `public`.

Las cuentas gratuitas tienen un límite de 100 descargas por hora. Las descargas se rigen por las condiciones de la propia cuenta Docker. Las organizaciones deben comprobar que el tipo de cuenta corresponde a su uso y revisar las [condiciones de Docker](https://www.docker.com/legal/docker-terms-use/). Para descargar desde un espacio propio, replica el repositorio y cambia `image:` en `docker-compose.yml` manteniendo el mismo digest.

## Ampliación

- Añade `compose.volume-2.yml` junto a `docker-compose.yml` en `COMPOSE_FILE` para incorporar otro servidor con almacenamiento propio. Con `SEAWEEDFS_REPLICATION=001` se guardan dos copias en el mismo rack. Dos contenedores en un mismo host comparten ese dominio de fallo.
- Añade `compose.storage.yml` para utilizar un directorio local, un disco dedicado o un sistema de archivos montado sobre iSCSI. Si usas un montaje dedicado, prepara un subdirectorio en ese sistema de archivos y deja vacío el punto de montaje subyacente. La comprobación previa valida el montaje declarado y Docker rechaza el arranque si el subdirectorio falta.
- Las instalaciones all-in-one requieren una migración explícita. Consulta [migración y copias](deploy/README.md#migracion-y-copias-de-seguridad) antes de arrancar sobre un proyecto existente.

## Decisión de despliegue · 2026-12-17

El [Compose oficial de SeaweedFS 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/docker/seaweedfs-compose.yml) establece los límites de los servicios y los parámetros de conexión. El proyecto reutiliza esos comandos, el digest DHI y los scripts de despliegue. Usa redes y volúmenes de Compose, comprobaciones en el host con la biblioteca estándar de Python y diagnósticos del CLI de SeaweedFS. La definición de DHI indica Apache-2.0 y UID/GID 65532. Revisa el contrato de la imagen y la recuperación al cambiar el digest o la topología de metadatos.
