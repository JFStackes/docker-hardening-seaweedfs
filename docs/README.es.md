# SeaweedFS con Docker Hardened Images

[English documentation](../README.md) · [Operación y verificación](deploy/README.md)

SeaweedFS 4.58 de un solo nodo sobre Debian 13 con la [imagen endurecida de Docker fijada por digest](https://hub.docker.com/hardened-images/catalog/dhi/seaweedfs/images/seaweedfs%2Fdebian-13%2F4/sha256-9921bc8e3f8d5ec259c2f4b008a9cc8b68bd7a72938b06b88d0e7dd804491d54/specifications). El master, el servidor de volúmenes y el filer escuchan en el loopback del contenedor. S3 exige credenciales y se publica en `http://127.0.0.1:8333` por defecto. El despliegue usa HTTP en la interfaz de loopback del host y funciona en un solo nodo.

## Puesta en marcha

Necesitas Docker Engine con Compose v2 o posterior, contenedores Linux y una cuenta de Docker con acceso a `dhi.io`. Ejecuta los comandos desde el directorio del proyecto. En Windows, usa `Copy-Item .env.example .env` en el primer paso.

1. En la primera instalación, ejecuta `cp .env.example .env` y restringe los permisos del archivo, por ejemplo con `chmod 600 .env` en Linux. Asigna a `SEAWEEDFS_S3_ACCESS_KEY` y `SEAWEEDFS_S3_SECRET_KEY` dos valores generados de forma independiente. Puedes ejecutar `openssl rand -hex 20` para generar cada valor. Si el puerto 8333 está ocupado, cambia `SEAWEEDFS_S3_PORT`.
2. Autentícate en el registro, descarga la imagen y levanta el servicio.

   ```sh
   docker login dhi.io
   docker compose config --quiet
   docker compose pull
   docker compose up -d
   curl --fail http://127.0.0.1:8333/readyz
   ```

   Usa en la URL el puerto que hayas configurado. Si el servicio está arrancando, repite la comprobación o consulta `docker compose logs --tail=100 seaweedfs`.

El volumen `seaweedfs-data` conserva los objetos y sus metadatos. Los scripts `deploy.sh` y `deploy.ps1` permiten operar el servicio. El [manual de operación](deploy/README.md) incluye la comprobación S3, el manejo de credenciales y el alcance de las copias de seguridad.

## Decisión de despliegue · 2026-12-17

El proyecto adopta el modo integrado `weed server -s3` con LevelDB2 local. Ejecutar el master, el servidor de volúmenes, el filer y la pasarela en contenedores distintos añadiría descubrimiento de servicios y coordinación del arranque. La imagen DHI fijada ejecuta SeaweedFS con UID 65532 y asigna ese mismo usuario al directorio `/data/filerldb2`, por lo que Compose puede inicializar el volumen directamente desde la imagen. El código y la definición de la imagen indican licencia Apache-2.0. Se consultó la documentación de SeaweedFS y Compose mediante Context7 y se contrastaron los parámetros con el [código de SeaweedFS 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/command/server.go). Revisa esta decisión si necesitas alta disponibilidad o al cambiar el digest.
