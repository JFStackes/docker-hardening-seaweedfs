# Operación de SeaweedFS

[Inicio rápido en español](../README.es.md) · [English quick start](../../README.md)

## Servicios y puertos

| Servicio | HTTP / gRPC en el contenedor | Persistencia | Función |
| --- | --- | --- | --- |
| `master` | `9333` / `19333` | `storage/master` | Topología, asignación de volúmenes y estado del master |
| `volume` | `8080` / `18080` | `storage/volume-1` | Datos de los objetos |
| `volume-2` (opcional) | `8080` / `18080` | `storage/volume-2` | Datos del segundo servidor |
| `filer` | `8888` / `18888` | `storage/filer` | Metadatos de archivos y buckets en LevelDB2 |
| `s3` | `8333` / `18333` | Identidades y JWT mediante archivos de solo lectura | Pasarela S3 |
| `nginx` (opcional) | `8443` HTTPS | Configuración y certificados de solo lectura | Proxy HTTPS para S3 |

Los servicios de SeaweedFS se resuelven por nombre en la red privada `backend`. S3 se conecta también a `edge` y publica HTTP. Nginx se conecta solo a `edge`, donde alcanza a `s3:8333`, y publica HTTPS si está habilitado. Los puertos de Master, Filer y los servidores de volúmenes quedan dentro de Docker. Los contenedores inician en orden de dependencia y SeaweedFS establece las conexiones cuando los servicios están disponibles. El master usa `-peers=none` para activar el modo de master único y recuperar el liderazgo al reanudar su estado.

SeaweedFS usa UID/GID `65532:65532` y Nginx `101:101`. Todos usan raíz de solo lectura, ninguna capability Linux, `no-new-privileges` y un tmpfs acotado con `noexec,nosuid,nodev`. Docker rota los registros con el driver `local` y concede 45 segundos a SeaweedFS para una parada ordenada. El master tiene desactivada la telemetría. La pasarela desactiva el endpoint HTTP de IAM, Iceberg, Lance, el broker y la creación implícita de buckets. Las operaciones S3 Tables forman parte del puerto HTTP de la pasarela en 4.58. [Contrato DHI](https://hub.docker.com/hardened-images/catalog/dhi/seaweedfs/guides) · [Rutas de SeaweedFS 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/s3api/s3api_tables.go) · [Imagen NGINX Unprivileged](https://github.com/nginx/docker-nginx-unprivileged)

## Operar y supervisar

El manifiesto único toma las rutas y el perfil activo de `.env`. Desde la raíz usa `./deploy.sh <acción>` o `./deploy.ps1 <acción>`.

| Acción | Comando equivalente | Efecto |
| --- | --- | --- |
| `init` | `python3 scripts/configure.py init` | Prepara los directorios locales activos y los archivos privados de S3 y JWT que falten |
| `check` | `python3 scripts/configure.py check` | Comprueba Compose, la topología, los orígenes y el modo de los binds, los permisos POSIX y ACL, y los archivos requeridos por los perfiles activos |
| `build` | `docker compose build` | Los servicios usan imágenes ya construidas |
| `start` | `docker compose up -d --no-build` | Ejecuta primero `check` y, con el perfil Nginx, `nginx -t` en un contenedor temporal. Después crea o actualiza el proyecto. Usa las imágenes locales y descarga las ausentes |
| `stop` | `docker compose stop` | Detiene los contenedores y conserva sus datos |
| `restart` | `docker compose restart` | Ejecuta primero `check` y reinicia los contenedores existentes. Usa `start` para aplicar cambios al Compose |
| `status` / `ps` | `docker compose ps` | Muestra estados y puerto publicado |
| `logs` | `docker compose logs --follow --tail=100` | Sigue los registros desde las últimas 100 líneas |
| `delete` | `docker compose --profile "*" down --rmi local --remove-orphans` | Retira contenedores y redes de todos los perfiles y conserva datos, configuración e imágenes fijadas |

Instala los archivos TLS antes de `init` si activas Nginx. Si operas con Compose directamente, ejecuta `init` y `python3 scripts/configure.py check --nginx-syntax` antes del primer `docker compose up -d`. `docker compose config --quiet` valida el modelo YAML. Para retirar Nginx de una instalación activa, ejecuta `docker compose --profile nginx stop nginx` y quita ese perfil de `.env`.

Usa `docker compose ps -a` y `docker compose logs --tail=100` para detectar salidas y bucles de reinicio. Para comprobar disponibilidad, usa herramientas del host y el binario `weed` ya incluido en DHI. El orden de `depends_on` se aplica al arrancar con Compose. La política `unless-stopped` actúa cuando el proceso termina o al volver el motor, y el estado del contenedor por sí solo resulta insuficiente para detectar fallos de lectura. [Reinicio en Docker](https://docs.docker.com/engine/containers/start-containers-automatically/)

| Componente | Comprobación |
| --- | --- |
| Master | Consulta `/cluster/status` desde la red privada para comprobar el liderazgo. El comando `volume.list` del [ejemplo de replicación](#replicación-y-capacidad) confirma que el master devuelve la topología. |
| Servidores de volúmenes | Con `volume.list`, compara nodos registrados, volúmenes activos y capacidad libre con el inventario previsto. Mide espacio e inodos en cada sistema de archivos desde el host. |
| Filer | Usa `fs.meta.cat` sobre el objeto de prueba para comprobar que se recuperan sus metadatos. |
| S3 | Comprueba `GET /readyz` desde el host con `curl --fail --max-time 5`. Añade un `GetObject` firmado con una identidad de solo lectura. La primera llamada comprueba el estado HTTP de la pasarela y la segunda recorre el camino de datos. |
| Nginx | Comprueba `GET /readyz` por HTTPS con la CA del cliente y repite el `GetObject` firmado por ese endpoint. |

Mantén las API internas sin publicar. Una sonda externa puede alertar por pérdida de liderazgo, nodos ausentes, errores S3 y antigüedad de copias. DHI carece de shell y herramientas HTTP en la variante usada, así que las comprobaciones HTTP se ejecutan fuera del contenedor. [Master 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/command/master.go) · [Sonda S3 4.58](https://raw.githubusercontent.com/seaweedfs/seaweedfs/4.58/weed/s3api/s3api_status_handlers.go) · [Guía DHI](https://hub.docker.com/hardened-images/catalog/dhi/seaweedfs/guides)

## S3 e identidades

`config/s3.example.json` ilustra un administrador, un lector/escritor y un lector. `python3 scripts/configure.py init` genera solo un administrador. Las credenciales reales viven en el archivo ignorado `config/s3.json`, montado como solo lectura y legible por el UID 65532. Genera valores separados con un gestor de secretos o con `openssl rand -hex 20`. Mantén las claves administrativas fuera de las aplicaciones y del monitor.

`check` valida el formato estático `identities`, exige una identidad activa y claves únicas, y rechaza valores de ejemplo, secretos cortos o repetitivos, nombres anónimos y acciones mal formadas. Los secretos deben tener al menos 32 caracteres ASCII imprimibles sin espacios. Usa acciones estáticas de SeaweedFS 4.58, como `Admin` o `Read:example-bucket`. El formato de este proyecto admite ámbitos por bucket exacto. Los documentos de políticas IAM avanzadas quedan fuera de este chequeo. [Configuración S3 de SeaweedFS](https://github.com/seaweedfs/seaweedfs/wiki/S3-Configuration)

Para un Docker Linux sin remapeo, el inicializador deja al propietario lectura y escritura y concede al UID 65532 una ACL de solo lectura, sin acceso para otros usuarios. Si administras el archivo manualmente, parte de modo `0600` y ejecuta `setfacl -m u:65532:r-- config/s3.json` como propietario. Tras reemplazar el archivo mediante un editor o gestor de secretos, ejecuta `check` y `docker compose up -d --no-deps --force-recreate s3` para que Docker vuelva a enlazarlo. Omite la identidad `anonymous` y mantén privados los ACL y las políticas de los buckets. [Credenciales S3](https://github.com/seaweedfs/seaweedfs/wiki/S3-Credentials)

Configura un perfil con `aws configure --profile seaweedfs-admin`. Introduce las credenciales de `config/s3.json`, la región `us-east-1` y el formato de salida `json`. Repite con las identidades limitadas que hayas provisionado. Para cada perfil, configura el direccionamiento por ruta con `aws configure set s3.addressing_style path --profile seaweedfs-admin`, sustituyendo el nombre del perfil al repetirlo. La instalación inicial incluye el administrador. El ejemplo utiliza también perfiles limitados para las identidades de lectura y escritura. Crea un bucket nuevo para la comprobación y usa el puerto configurado en `.env`.

```sh
endpoint=http://127.0.0.1:8333
aws --profile seaweedfs-admin --endpoint-url "$endpoint" s3 mb s3://example-bucket
aws --profile seaweedfs-writer --endpoint-url "$endpoint" s3 cp README.md s3://example-bucket/check.txt
aws --profile seaweedfs-reader --endpoint-url "$endpoint" s3 cp s3://example-bucket/check.txt -
aws --no-sign-request --endpoint-url "$endpoint" s3 ls s3://example-bucket/
```

La última llamada debe devolver acceso denegado. Antes de rotar una clave, añade y prueba la nueva credencial, actualiza los clientes y elimina la antigua una vez completado el cambio. Usa `List:bucket`, `Read:bucket` y `Write:bucket` según el acceso requerido. `Write` permite modificar datos del bucket y debe reservarse para clientes que lo necesiten. Prueba también el rechazo de operaciones fuera del bucket asignado.

## JWT interno y cifrado

`init` crea `config/security.toml` desde `config/security.example.toml` con 32 bytes aleatorios codificados en 64 caracteres hexadecimales y una caducidad inicial de 10 segundos. Filer y S3 montan el mismo archivo en `/etc/seaweedfs/security.toml` en modo de solo lectura. El inicializador conserva los archivos existentes, incluso si hay que corregirlos antes de arrancar. Al actualizar una instalación existente, ejecuta `init` y `check` antes de `start` para crear el archivo obligatorio y aplicar los montajes nuevos. Conserva el archivo en la copia de configuración.

En SeaweedFS 4.58, esta clave compartida exige un token administrativo en las llamadas IAM gRPC del Filer y autentica las escrituras HTTP del Filer. La caducidad corresponde a esos tokens. Las identidades de la API S3 siguen usando SigV4. Las lecturas HTTP del Filer, el resto de su servicio gRPC y los volúmenes quedan fuera de esta protección. El tráfico entre servicios circula sin TLS, por lo que las redes privadas siguen siendo una parte necesaria del aislamiento. Si existen herramientas internas que escriben por HTTP al Filer o llaman a su IAM gRPC, deben firmar sus solicitudes. [Configuración de seguridad 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/command/scaffold/security.toml) · [IAM gRPC del Filer 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/command/filer.go)

El despliegue no configura cifrado SSE-S3 por defecto en los buckets. Los objetos que se escriben sin cifrado quedan legibles para quien pueda acceder a sus datos en disco o copias. HTTPS protege el tramo cliente–Nginx. Si una instalación existente tiene políticas de cifrado por bucket, esas políticas siguen aplicándose a sus escrituras. [Aplicación del cifrado por bucket en 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/s3api/s3api_object_handlers_put.go)

## Ampliar la capacidad de almacenamiento

Cada servicio monta un directorio exclusivo del host en `/data/filerldb2`. El directorio debe existir y permitir escritura al UID/GID mapeado desde `65532:65532`.

### Dimensionar VOLUME_MAX

`SEAWEEDFS_VOLUME_MAX` y `SEAWEEDFS_VOLUME_2_MAX` se pasan como `weed volume -max` al servidor correspondiente. Con un directorio de datos, cada valor limita la cantidad de volúmenes SeaweedFS, incluidas las réplicas alojadas allí. El master define el tamaño objetivo de cada volumen con `-volumeSizeLimitMB`. En 4.58 el valor predeterminado es 30 720 MiB (30 GiB), y el límite nominal con diez volúmenes es 300 GiB de datos por servidor antes de reservas.

1. Obtén la capacidad que puedes dedicar a los datos en cada sistema de archivos. Usa `df -B1` sobre el montaje real. Para un disco en uso, ten en cuenta los datos SeaweedFS existentes y el espacio consumido o reservado por otros servicios.
2. Descuenta la reserva de espacio libre y un margen para índices, crecimiento y compactación. Configura `SEAWEEDFS_VOLUME_MIN_FREE` como umbral de protección, por ejemplo `5` para el 5 % o `10GiB` para una cantidad fija.
3. Usa como límite inicial `floor((capacidad asignada − reserva − margen operativo) / tamaño por volumen)` en unidades homogéneas. Por ejemplo, 900 GiB asignados menos 90 GiB de reserva y 60 GiB de margen permiten `SEAWEEDFS_VOLUME_MAX=25` con volúmenes de 30 GiB. Comprueba los volúmenes que ya existen antes de cambiar el máximo y revisa la capacidad efectiva con `volume.list`.

Si varios directorios o servidores comparten el mismo sistema de archivos, reparte ese presupuesto entre ellos. Con `001`, cada copia ocupa un slot en su propio servidor y dos copias consumen aproximadamente el doble de espacio. `-max=0` delega el cálculo al servidor en función del espacio libre y el tamaño de volumen. Usa un valor explícito cuando necesites reservar capacidad para otros procesos o cuando varios servidores compartan disco. `-max` cuenta volúmenes. El espacio real sigue dependiendo del crecimiento de los archivos y del umbral de espacio libre. [Parámetros del Volume Server](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/command/volume.go) · [Parámetros del Master](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/command/master.go)

### Usar un directorio en el host

Las variables `SEAWEEDFS_MASTER_PATH`, `SEAWEEDFS_FILER_PATH`, `SEAWEEDFS_VOLUME_PATH` y `SEAWEEDFS_VOLUME_2_PATH` seleccionan los orígenes en `.env`. Usa un directorio separado para cada servicio. `init` prepara los directorios locales que falten bajo `./storage/` para los servicios activos. Si una ruta está fuera de `./storage/`, indica su variable `*_MOUNT` correspondiente y prepara el directorio en el sistema de archivos ya montado. Los bind mounts usan `create_host_path: false`.

### Validación opcional de montajes dedicados

Un disco local o iSCSI debe estar montado en el host del motor. El proyecto trabaja con el sistema de archivos ya montado. Para el servidor base, configura por ejemplo:

```dotenv
SEAWEEDFS_VOLUME_MOUNT=/mnt/example-disk
SEAWEEDFS_VOLUME_PATH=/mnt/example-disk/seaweedfs-volume-1
```

1. En el host del motor, confirma el montaje con `findmnt --mountpoint /mnt/example-disk`. Crea el subdirectorio de datos solo después de comprobar el montaje y dale permiso de escritura al UID/GID mapeado.
2. Deja vacío el directorio que actúa como punto de montaje en el disco del sistema. El subdirectorio `seaweedfs-volume-1` debe existir únicamente en el disco dedicado. Para otro servicio, configura su variable `*_MOUNT` correspondiente.
3. Ejecuta `./deploy.sh check` en el host del motor. Rechaza una raíz no montada, el sistema de archivos raíz del host, el propio punto de montaje como origen y un subdirectorio ausente. El arranque directo y el posterior a un reinicio también dependen de que el subdirectorio exista. Docker tiene prohibido crearlo y falla al montar si el disco no está disponible. Una vez montado, vuelve a ejecutar `./deploy.sh start` si el motor no reintentó el arranque.

Haz la validación en el mismo host y espacio de montajes que utiliza Docker. Si el directorio subyacente tuviera un subdirectorio con el mismo nombre, el motor podría montarlo durante un reinicio. Retirar el disco de un servicio en marcha exige detener primero los procesos que lo usan.

#### Orden de arranque del host

El reinicio automático de Docker usa la configuración del contenedor existente. No ejecuta `deploy.sh check` ni vuelve a aplicar `depends_on`. En un host Linux dedicado con systemd, declara el montaje mediante una unidad conocida por systemd y ordena `docker.service` después del montaje con un drop-in local. Ejemplo para un punto de montaje ficticio:

```ini
[Unit]
RequiresMountsFor=/mnt/example-disk
```

`RequiresMountsFor` afecta al daemon completo, incluidos sus otros proyectos. Para iSCSI, la red y el inicio de sesión del iniciador preceden al montaje del sistema de archivos. Configura la unidad de montaje como dependencia de red con `_netdev` y enlázala a las unidades de conexión y dispositivo que use la distribución. Comprueba la dependencia efectiva de Docker y la identidad del sistema de archivos con `systemctl show docker.service -p RequiresMountsFor -p After` y `findmnt --mountpoint /mnt/example-disk`. El repositorio conserva esas unidades en el ámbito del operador. [Dependencias systemd](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html#RequiresMountsFor=) · [Montajes de red en systemd](https://www.freedesktop.org/software/systemd/man/latest/systemd.mount.html#_netdev)

## Replicación y capacidad

Los dígitos de `SEAWEEDFS_REPLICATION` cuentan copias adicionales respecto a la original. De izquierda a derecha representan centros de datos distintos, racks distintos dentro del mismo centro y otros servidores dentro del mismo rack. SeaweedFS 4.58 admite valores de tres dígitos hasta `255`. [Replicación oficial](https://github.com/seaweedfs/seaweedfs/wiki/Replication) · [Implementación 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/storage/super_block/replica_placement.go)

| Política | Topología mínima | Copias |
| --- | --- | --- |
| `000` | Un servidor | 1 |
| `001` | Dos servidores en el mismo rack | 2 |
| `002` | Tres servidores en el mismo rack | 3 |
| `010` | Dos racks en el mismo centro | 2 |
| `100` | Dos centros de datos | 2 |
| `111` | Dos servidores en un rack, otro rack en ese centro y otro centro | 4 |

Para `001`, configura en `.env`:

```dotenv
COMPOSE_PROFILES=volume-2
SEAWEEDFS_REPLICATION=001
```

Ambos servidores usan `dc1/rack1` de forma predeterminada. Ejecuta `./deploy.sh init` antes de arrancar el perfil. Si necesitas un servidor adicional, añade un servicio al mismo manifiesto con un nombre DNS y un directorio exclusivo. Evita escalar un servicio que tenga su origen de datos compartido. Para topologías con más racks o centros, configura los parámetros `-rack` y `-dataCenter` de cada servicio. `check` verifica la topología declarada. Una asignación también requiere servidores registrados y espacio libre. El master y el filer reciben la misma política para las escrituras nuevas. Los objetos que ya existen conservan la colocación de sus volúmenes.

Tras escribir un objeto de prueba con S3, consulta sus metadatos y localiza el ID de volumen de cada chunk:

```sh
printf 'fs.meta.cat /buckets/example-bucket/check.txt\n' |
  docker compose exec -T master /usr/bin/weed shell -master=master:9333 -filer=filer:8888
printf 'volume.list -v=5\n' |
  docker compose exec -T master /usr/bin/weed shell -master=master:9333 -filer=filer:8888
```

Para `001`, el mismo ID debe figurar bajo dos nodos del mismo rack. Una copia adicional consume aproximadamente otra copia de la capacidad de los objetos. Usar dos contenedores en un host puede aislar fallos de disco si los discos son independientes. Ambos comparten el fallo del host y el master y el filer siguen siendo únicos. La replicación tampoco sustituye las copias de seguridad.

## HTTPS con Nginx

Define `COMPOSE_PROFILES=nginx` o `COMPOSE_PROFILES=volume-2,nginx` en `.env`. Por defecto, Nginx publica en `127.0.0.1:443`. Usa `NGINX_BIND` y `NGINX_HTTPS_PORT` para cambiar esa escucha. Si Docker rootless no puede publicar el puerto 443, elige un puerto libre superior a 1023. El endpoint HTTP directo sigue disponible en `127.0.0.1:8333` por defecto. Si los clientes necesitan acceso remoto, publica HTTPS en la IP prevista y conserva el bind del endpoint HTTP en loopback.

El proxy usa TLS 1.2 y 1.3 y reenvía HTTP/1.1 a `s3:8333`. El DNS integrado de Docker actualiza la IP del upstream al recrear S3. Nginx conserva el `Host`, la ruta y la consulta que usa SigV4. El proxy transmite solicitudes y respuestas sin buffering, admite el tamaño que acepte la pasarela y usa tiempos de espera de 300 segundos entre operaciones de lectura o escritura durante la transferencia. Usa direcciones S3 por ruta y URLs prefirmadas con el mismo endpoint HTTPS que usará el cliente. [Directivas de proxy](https://nginx.org/en/docs/http/ngx_http_proxy_module.html) · [Resolución dinámica](https://nginx.org/en/docs/http/ngx_http_upstream_module.html#resolve)

### Archivos TLS y primera instalación

Instala el certificado PEM en `config/tls/server.crt` y su clave privada PEM sin contraseña en `config/tls/server.key`. Ambos deben ser archivos regulares legibles por el operador. Con Docker sin remapeo, usa modo `0644` para el certificado, modo `0600` para la clave y una ACL de lectura para el UID 101 en la clave. En un daemon con mapeo de usuarios usa el UID correspondiente y configura `NGINX_READER_UID` y `NGINX_READER_GID` en `.env`. La ACL puede mostrar la clave como `0640`. `check` comprueba permisos, legibilidad y que el certificado y la clave correspondan.

Para un certificado emitido por una CA, copia a `server.crt` el certificado del servidor seguido por los intermedios que entregue la CA, en orden. El SAN debe cubrir el nombre DNS o la IP que utilizará el cliente. Copia la clave privada correspondiente a `server.key` y aplica los permisos indicados. Si la CA es privada, distribuye su certificado raíz por un canal de confianza.

Para una instalación local nueva, genera explícitamente un certificado autofirmado con SAN para `localhost` y `127.0.0.1`. Este ejemplo solo publica los archivos si están ausentes. Adapta el SAN al endpoint antes de solicitar el certificado.

```sh
mkdir -p config/tls
(
  set -e
  umask 077
  for file in config/tls/server.crt config/tls/server.key; do
    if [ -e "$file" ] || [ -L "$file" ]; then
      printf 'Ya existe %s\n' "$file" >&2
      exit 1
    fi
  done
  staging=$(mktemp -d config/tls/.new.XXXXXX)
  trap 'rm -rf -- "$staging"' EXIT
  openssl req -x509 -newkey rsa:3072 -nodes -days 90 -subj '/CN=localhost' \
    -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' \
    -keyout "$staging/server.key" -out "$staging/server.crt"
  chmod 0644 "$staging/server.crt"
  setfacl -m u:101:r-- "$staging/server.key"
  ln "$staging/server.key" config/tls/server.key
  ln "$staging/server.crt" config/tls/server.crt
)
./deploy.sh init
./deploy.sh check
./deploy.sh start
```

Los scripts conservan los certificados y sus claves. Tras configurar el perfil AWS CLI, prueba el HTTPS autofirmado usando el certificado del servidor como ancla de confianza. Para una CA privada, usa el bundle PEM de la CA. Con una CA pública que el cliente ya reconozca, usa la confianza del sistema. [OpenSSL req](https://docs.openssl.org/3.5/man1/openssl-req/) · [AWS_CA_BUNDLE](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-envvars.html)

```sh
export AWS_CA_BUNDLE="$PWD/config/tls/server.crt"
endpoint=https://127.0.0.1
curl --fail --cacert "$AWS_CA_BUNDLE" "$endpoint/readyz"
aws --profile seaweedfs-admin --endpoint-url "$endpoint" s3 ls
aws --no-sign-request --endpoint-url "$endpoint" s3 ls
```

La última operación debe devolver acceso denegado. En PowerShell define `$env:AWS_CA_BUNDLE = (Resolve-Path config/tls/server.crt).Path`. Actualiza el puerto en el endpoint si cambiaste `NGINX_HTTPS_PORT`. La variable `SEAWEEDFS_S3_EXTERNAL_URL` permite declarar el endpoint externo para las funciones que lo usen. El proxy conserva el host original y funciona con el valor por defecto vacío.

### Renovación

Prepara el par nuevo fuera de las rutas activas, con SAN válido, cadena completa y los permisos anteriores. Conserva una copia protegida del par anterior. Sustituye ambos archivos en el mismo mantenimiento y verifica el nuevo par mediante `check` y una ejecución de `nginx -t` con los binds nuevos. Recrea solo el proxy para enlazar los archivos nuevos y vuelve a comprobar HTTPS y una petición S3 firmada.

```sh
./deploy.sh check
docker compose run --rm --no-deps --pull never -T nginx -t
docker compose up -d --no-deps --force-recreate nginx
```

Gestiona la confianza del cliente antes del cambio si cambias la CA o renuevas un autofirmado. Un reinicio del contenedor conserva el bind anterior cuando se reemplaza el archivo de forma atómica.

## Imágenes sin conexión

En un host conectado con la misma arquitectura que el destino, activa los perfiles que necesitarás, autentícate en `dhi.io` si falta la imagen SeaweedFS y descarga solo las imágenes ausentes. Desde Bash, exporta las imágenes exactas y guarda sus IDs locales junto al archivo.

```bash
docker compose pull --policy missing
mapfile -t images < <(docker compose config --images | sort -u)
docker image inspect --format '{{.Id}} {{join .RepoDigests " "}}' "${images[@]}" > seaweedfs-images.ids
docker image save -o seaweedfs-images.tar "${images[@]}"
sha256sum seaweedfs-images.tar seaweedfs-images.ids > seaweedfs-images.sha256
```

Transfiere los tres archivos por un canal de confianza. En el host aislado, verifica las sumas, importa el tar y comprueba que Docker reconozca las referencias del Compose.

```bash
sha256sum -c seaweedfs-images.sha256
docker image load -i seaweedfs-images.tar
mapfile -t images < <(docker compose config --images | sort -u)
docker image inspect --format '{{.Id}}' "${images[@]}"
```

Si el almacén local no restaura alguna referencia por digest, verifica el ID importado contra `seaweedfs-images.ids` y usa ese ID completo como `image: sha256:…` junto con `pull_policy: never` en un `compose.local.yml` para los servicios afectados. Un mismo ID sirve para todos los servicios SeaweedFS. Activa el override con `COMPOSE_FILE=docker-compose.yml:compose.local.yml` en el entorno de despliegue. Tras preparar los archivos con `init` y verificar con `check`, `start` puede usar las imágenes importadas. Con las referencias fijadas disponibles localmente, también puedes exigir un arranque sin acceso a registros mediante `docker compose up -d --no-build --pull never`. [Exportación de imágenes](https://docs.docker.com/reference/cli/docker/image/save/) · [Importación de imágenes](https://docs.docker.com/reference/cli/docker/image/load/)

## Podman y SELinux

El proyecto usa redes, volúmenes y configuración Compose, y prescinde del socket Docker dentro de los contenedores. Una futura migración debe comprobar el proveedor que ejecute `podman compose`, la activación con `COMPOSE_PROFILES`, redes privadas, bind mounts y la política de reinicio de ese proveedor. La ejecución con Podman no forma parte de la validación Docker.

- En rootless o con `userns-remap`, identifica las correspondencias de `65532:65532` para SeaweedFS y `101:101` para Nginx. Define `SEAWEEDFS_READER_UID`, `SEAWEEDFS_READER_GID`, `NGINX_READER_UID` y `NGINX_READER_GID` en `.env` según corresponda. `init` y `check` usan esos IDs para crear o comprobar los permisos. En Podman revisa `podman unshare cat /proc/self/uid_map` y `gid_map` o el mapeo efectivo si usas `keep-id`.
- En SELinux enforcing, aplica la etiqueta de la política del host a los archivos y subdirectorios que se montan. `:Z` asigna una etiqueta privada y `:z` una compartida. Los binds con `create_host_path: false` emplean la API estricta de montaje. Comprueba el acceso en el contenedor y reaplica la etiqueta necesaria al reemplazar las identidades, el JWT o el par TLS. La comprobación previa del host cubre permisos POSIX y ACL. [Bind mounts de Docker](https://docs.docker.com/engine/storage/bind-mounts/) · [UID y etiquetas en Podman](https://docs.podman.io/en/latest/markdown/podman-run.1.html)
- Docker usa el driver de logs `local`. Si tu proveedor Podman no lo admite, usa un override con un driver y una política de retención compatibles. Verifica también el arranque tras reiniciar el motor y el rechazo ante un origen de bind ausente.

<a id="migracion-y-copias-de-seguridad"></a>

## Migración y copias de seguridad

El despliegue inicia con directorios de datos propios. Una instalación anterior puede tener el volumen único `seaweedfs-data`, volúmenes separados o bind mounts. Identifica los orígenes reales antes de iniciar una migración. Para migrar, conserva la revisión anterior y sus credenciales, detén escrituras, realiza una copia consistente y levanta el despliegue nuevo con otro nombre de proyecto y puerto. Migra con un cliente S3 o con una restauración de metadatos y chunks ensayada en aislamiento. Una copia S3 de los objetos actuales puede requerir pasos adicionales para históricos, políticas, ACL y configuración de buckets. Verifica recuentos, contenido y permisos antes de cambiar consumidores. Comprueba que el puerto de prueba y los directorios de datos sean independientes durante la migración.

Detén el servicio para copiar de forma consistente los datos del master, del filer y de todos los servidores de volúmenes. Conserva propietarios, permisos, ACL, configuración y digests. Protege por separado las identidades, el JWT y la clave TLS. Guarda la copia fuera del host y prueba una restauración a directorios vacíos en otro proyecto. Antes de cambiar el digest, verifica también la compatibilidad de los datos.

<a id="licencias-y-redistribucion"></a>

## Licencias y redistribución

SeaweedFS 4.58 y la variante DHI Community referenciada se ofrecen bajo Apache-2.0. Esa imagen se descarga desde `dhi.io` mediante una cuenta Docker. El proxy opcional usa la imagen NGINX Unprivileged del registro de GitHub. Si en el futuro se distribuye una copia de las imágenes o de código licenciado, revisa los SBOM y las licencias de los paquetes incluidos, conserva los avisos y archivos de licencia aplicables y comprueba los requisitos de Apache-2.0, sección 4, para los componentes que la usan. Las condiciones del registro y de las variantes comerciales se consultan por separado. [Licencia de SeaweedFS 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/LICENSE) · [Docker Hardened Images](https://docs.docker.com/dhi/) · [Distribución bajo Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0)

El repositorio de JFStack carece de una licencia propia declarada para sus scripts y su configuración. La entrega a terceros está sujeta a la autorización de sus titulares y a las condiciones acordadas.

## Verificación

Ejecuta `python3 -m unittest discover -s tests -v` para comprobar credenciales, JWT, los cuatro conjuntos de perfiles, los binds y los requisitos TLS. Estas pruebas usan Docker Compose, herramientas ACL y OpenSSL para los certificados desechables.

Para comprobar la pasarela y el proxy en Docker, ten disponibles localmente las dos imágenes fijadas e instala `boto3` en el entorno de pruebas. Ejecuta `SEAWEEDFS_RUN_INTEGRATION=1 python3 -m unittest discover -s tests -p test_runtime.py -v`. Usa directorios temporales, puertos asignados por Docker, certificados y credenciales desechables. Comprueba la colocación `000` y `001`, la autenticación S3 directa y por HTTPS, TLS 1.2 y 1.3, una URL prefirmada y la persistencia tras recrear los contenedores.
