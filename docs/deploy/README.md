# Operación de SeaweedFS

[Inicio rápido en español](../README.es.md) · [English quick start](../../README.md)

## Servicios y puertos

| Servicio | HTTP / gRPC en el contenedor | Persistencia | Función |
| --- | --- | --- | --- |
| `master` | `9333` / `19333` | `master-data` | Topología, asignación de volúmenes y estado del master |
| `volume` | `8080` / `18080` | `volume-data` | Datos de los objetos |
| `filer` | `8888` / `18888` | `filer-data` | Metadatos de archivos y buckets en LevelDB2 |
| `s3` | `8333` / `18333` | Archivo de identidades de solo lectura | Pasarela S3 |

Los servicios se resuelven por nombre en la red privada `backend`. Solo S3 se conecta además a la red `edge` y publica HTTP. Su gRPC queda dentro de Docker. Master, Filer y Volume Server tienen APIs de administración o datos que deben seguir en la red privada. Los contenedores inician en orden de dependencia y SeaweedFS establece las conexiones cuando los servicios están disponibles. El master usa `-peers=none` para activar el modo de master único y recuperar el liderazgo al reanudar su estado.

Todos usan UID/GID `65532:65532`, raíz de solo lectura, ninguna capability Linux, `no-new-privileges` y un tmpfs acotado con `noexec,nosuid,nodev`. Docker rota los registros con el driver `local` y concede 45 segundos para una parada ordenada. El master tiene desactivada la telemetría. La pasarela desactiva IAM administrativo, Iceberg, Lance, el broker y la creación implícita de buckets. Las operaciones S3 Tables forman parte del puerto HTTP de la pasarela en 4.58. [Contrato DHI](https://hub.docker.com/hardened-images/catalog/dhi/seaweedfs/guides) · [Rutas de SeaweedFS 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/s3api/s3api_tables.go)

## Operar y supervisar

Los scripts y Docker Compose admiten la misma selección de archivos a través de `COMPOSE_FILE` en `.env`. Si seleccionas varios usa `:` en Linux y `;` en Windows. Desde la raíz usa `./deploy.sh <acción>` o `./deploy.ps1 <acción>`.

| Acción | Comando equivalente | Efecto |
| --- | --- | --- |
| `check` | `python3 scripts/configure.py check` | Comprueba los archivos efectivos, el JSON privado, la topología configurada y los montajes con validación activada |
| `build` | `docker compose build` | Los cuatro servicios consumen una imagen ya construida. Se descarga con `docker compose pull` |
| `start` | `docker compose up -d --build` | Ejecuta primero `check`, luego crea o actualiza el proyecto |
| `stop` | `docker compose stop` | Detiene los contenedores y conserva sus datos |
| `restart` | `docker compose restart` | Ejecuta primero `check` y reinicia los contenedores existentes. Usa `start` para aplicar cambios al Compose |
| `status` / `ps` | `docker compose ps` | Muestra estados y puerto publicado |
| `logs` | `docker compose logs --follow --tail=100` | Sigue los registros desde las últimas 100 líneas |
| `delete` | `docker compose down --rmi local --remove-orphans` | Retira contenedores y redes del proyecto y conserva volúmenes, credenciales e imagen DHI |

Con comandos directos, ejecuta `check` antes de `docker compose up -d`. `docker compose config --quiet` valida el modelo YAML. Si la descarga devuelve `401 Unauthorized`, autentícate con `docker login dhi.io`.

Usa `docker compose ps -a` y `docker compose logs --tail=100` para detectar salidas y bucles de reinicio. Para comprobar disponibilidad, usa herramientas del host y el binario `weed` ya incluido en DHI. El orden de `depends_on` se aplica al arrancar con Compose. La política `unless-stopped` actúa cuando el proceso termina o al volver el motor, y el estado del contenedor por sí solo resulta insuficiente para detectar fallos de lectura. [Reinicio en Docker](https://docs.docker.com/engine/containers/start-containers-automatically/)

| Componente | Comprobación |
| --- | --- |
| Master | Consulta `/cluster/status` desde la red privada para comprobar el liderazgo. El comando `volume.list` del [ejemplo de replicación](#replicación-y-capacidad) confirma que el master devuelve la topología. |
| Servidores de volúmenes | Con `volume.list`, compara nodos registrados, volúmenes activos y capacidad libre con el inventario previsto. Mide espacio e inodos en cada sistema de archivos desde el host. |
| Filer | Usa `fs.meta.cat` sobre el objeto de prueba para comprobar que se recuperan sus metadatos. |
| S3 | Comprueba `GET /readyz` desde el host con `curl --fail --max-time 5`. Añade un `GetObject` firmado con una identidad de solo lectura. La primera llamada comprueba el estado HTTP de la pasarela y la segunda recorre el camino de datos. |

Mantén las API internas sin publicar. Una sonda externa puede alertar por pérdida de liderazgo, nodos ausentes, errores S3 y antigüedad de copias. DHI carece de shell y herramientas HTTP en la variante usada, así que las comprobaciones HTTP se ejecutan fuera del contenedor. [Master 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/command/master.go) · [Sonda S3 4.58](https://raw.githubusercontent.com/seaweedfs/seaweedfs/4.58/weed/s3api/s3api_status_handlers.go) · [Guía DHI](https://hub.docker.com/hardened-images/catalog/dhi/seaweedfs/guides)

## S3 e identidades

`config/s3.example.json` ilustra un administrador, un lector/escritor y un lector. `python3 scripts/configure.py init` genera solo un administrador. Las credenciales reales viven en el archivo ignorado `config/s3.json`, montado como solo lectura y legible por el UID 65532. Genera valores separados con un gestor de secretos o con `openssl rand -hex 20`. Mantén las claves administrativas fuera de las aplicaciones y del monitor.

`check` valida el formato estático `identities`, exige una identidad activa y claves únicas, y rechaza valores de ejemplo, secretos cortos o repetitivos, nombres anónimos y acciones mal formadas. Los secretos deben tener al menos 32 caracteres ASCII imprimibles sin espacios. Usa acciones estáticas de SeaweedFS 4.58, como `Admin` o `Read:example-bucket`. El formato de este proyecto admite ámbitos por bucket exacto. Los documentos de políticas IAM avanzadas quedan fuera de este chequeo. [Configuración S3 de SeaweedFS](https://github.com/seaweedfs/seaweedfs/wiki/S3-Configuration)

Para un Docker Linux sin remapeo, el inicializador deja al propietario lectura y escritura y concede al UID 65532 una ACL de solo lectura, sin acceso para otros usuarios. Si administras el archivo manualmente, parte de modo `0600` y ejecuta `setfacl -m u:65532:r-- config/s3.json` como propietario. En un daemon con user namespaces, usa el UID correspondiente en el host con `python3 scripts/configure.py init --reader-uid UID`. Tras reemplazar el archivo mediante un editor o gestor de secretos, comprueba los permisos y ejecuta `docker compose up -d --force-recreate s3` para que Docker vuelva a enlazar el archivo nuevo. El campo `-config` exige autenticación incluso si se carga un JSON vacío. Omite la identidad `anonymous` y mantén privados los ACL y las políticas de los buckets. [Credenciales S3](https://github.com/seaweedfs/seaweedfs/wiki/S3-Credentials)

Configura perfiles de AWS CLI con `aws configure --profile seaweedfs-admin` y los perfiles equivalentes para las identidades limitadas. Una región como `us-east-1` sirve para empezar. Este ejemplo usa los nombres ficticios de la plantilla. Crea un bucket nuevo para la comprobación y cambia el puerto si lo has configurado en `.env`.

```sh
endpoint=http://127.0.0.1:8333
aws --profile seaweedfs-admin --endpoint-url "$endpoint" s3 mb s3://example-bucket
aws --profile seaweedfs-writer --endpoint-url "$endpoint" s3 cp README.md s3://example-bucket/check.txt
aws --profile seaweedfs-reader --endpoint-url "$endpoint" s3 cp s3://example-bucket/check.txt -
aws --no-sign-request --endpoint-url "$endpoint" s3 ls s3://example-bucket/
```

La última llamada debe devolver acceso denegado. Antes de rotar una clave, añade y prueba la nueva credencial, actualiza los clientes y elimina la antigua una vez completado el cambio. Usa `List:bucket`, `Read:bucket` y `Write:bucket` según el acceso requerido. `Write` permite modificar datos del bucket y debe reservarse para clientes que lo necesiten. Prueba también el rechazo de operaciones fuera del bucket asignado.

## Ampliar la capacidad de almacenamiento

Puedes usar los volúmenes gestionados por Docker en un servidor, VM u homelab. Cada servicio de datos monta un volumen independiente en `/data/filerldb2`, que la imagen asigna a 65532:65532. En un bind mount, el directorio debe existir y permitir escritura al UID/GID mapeado.

### Dimensionar VOLUME_MAX

`SEAWEEDFS_VOLUME_MAX` y `SEAWEEDFS_VOLUME_2_MAX` se pasan como `weed volume -max` al servidor correspondiente. Con un directorio de datos, cada valor limita la cantidad de volúmenes SeaweedFS, incluidas las réplicas alojadas allí. El master define el tamaño objetivo de cada volumen con `-volumeSizeLimitMB`. En 4.58 el valor predeterminado es 30 720 MiB (30 GiB), y el límite nominal con diez volúmenes es 300 GiB de datos por servidor antes de reservas.

1. Obtén la capacidad que puedes dedicar a los datos en cada sistema de archivos. Usa `df -B1` sobre el montaje real. Para un disco en uso, ten en cuenta los datos SeaweedFS existentes y el espacio consumido o reservado por otros servicios.
2. Descuenta la reserva de espacio libre y un margen para índices, crecimiento y compactación. Configura `SEAWEEDFS_VOLUME_MIN_FREE` como umbral de protección, por ejemplo `5` para el 5 % o `10GiB` para una cantidad fija.
3. Usa como límite inicial `floor((capacidad asignada − reserva − margen operativo) / tamaño por volumen)` en unidades homogéneas. Por ejemplo, 900 GiB asignados menos 90 GiB de reserva y 60 GiB de margen permiten `SEAWEEDFS_VOLUME_MAX=25` con volúmenes de 30 GiB. Comprueba los volúmenes que ya existen antes de cambiar el máximo y revisa la capacidad efectiva con `volume.list`.

Si varios directorios o servidores comparten el mismo sistema de archivos, reparte ese presupuesto entre ellos. Con `001`, cada copia ocupa un slot en su propio servidor y dos copias consumen aproximadamente el doble de espacio. `-max=0` delega el cálculo al servidor en función del espacio libre y el tamaño de volumen. Usa un valor explícito cuando necesites reservar capacidad para otros procesos o cuando varios servidores compartan disco. `-max` cuenta volúmenes. El espacio real sigue dependiendo del crecimiento de los archivos y del umbral de espacio libre. [Parámetros del Volume Server](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/command/volume.go) · [Parámetros del Master](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/command/master.go)

### Usar un directorio en el host

Para un directorio local añade en `.env`:

```dotenv
COMPOSE_FILE=docker-compose.yml:compose.storage.yml
SEAWEEDFS_VOLUME_PATH=./storage/volume-1
```

Prepara ese directorio y sus permisos antes de arrancar. Para aplicar bind mounts al master, filer u otros servidores, copia la definición del servicio de `compose.storage.yml` a un `compose.local.yml` e indica un origen diferente para cada uno. Incluye ese archivo al final de `COMPOSE_FILE`. Conserva `create_host_path: false`, el destino y volúmenes separados.

### Validación opcional de montajes dedicados

Un disco local o iSCSI debe estar montado en el host del motor. El proyecto trabaja con el sistema de archivos ya montado. Para el servidor base, configura por ejemplo:

```dotenv
SEAWEEDFS_VOLUME_MOUNT=/mnt/example-disk
SEAWEEDFS_VOLUME_PATH=/mnt/example-disk/seaweedfs-volume-1
```

1. En el host del motor, confirma el montaje con `findmnt --mountpoint /mnt/example-disk`. Crea el subdirectorio de datos solo después de comprobar el montaje y dale permiso de escritura al UID/GID mapeado.
2. Deja vacío el directorio que actúa como punto de montaje en el disco del sistema. El subdirectorio `seaweedfs-volume-1` debe existir únicamente en el disco dedicado. En un override para otro servicio, asigna la etiqueta `org.jfstack.seaweedfs.storage-mount` a su propia raíz esperada.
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
COMPOSE_FILE=docker-compose.yml:compose.volume-2.yml
SEAWEEDFS_REPLICATION=001
```

Ambos servidores usan `dc1/rack1` de forma predeterminada. Añade más servicios y volúmenes siguiendo ese override, con nombres DNS y orígenes propios. Para topologías con más racks o centros, configura los parámetros `-rack` y `-dataCenter` de cada servicio. `check` verifica la topología declarada. Una asignación también requiere servidores registrados y espacio libre. El master y el filer reciben la misma política para las escrituras nuevas. Los objetos que ya existen conservan la colocación de sus volúmenes.

Tras escribir un objeto de prueba con S3, consulta sus metadatos y localiza el ID de volumen de cada chunk:

```sh
printf 'fs.meta.cat /buckets/example-bucket/check.txt\n' |
  docker compose exec -T master /usr/bin/weed shell -master=master:9333 -filer=filer:8888
printf 'volume.list -v=5\n' |
  docker compose exec -T master /usr/bin/weed shell -master=master:9333 -filer=filer:8888
```

Para `001`, el mismo ID debe figurar bajo dos nodos del mismo rack. Una copia adicional consume aproximadamente otra copia de la capacidad de los objetos. Usar dos contenedores en un host puede aislar fallos de disco si los discos son independientes. Ambos comparten el fallo del host y el master y el filer siguen siendo únicos. La replicación tampoco sustituye las copias de seguridad.

## HTTPS con Traefik o NGINX

Un proxy en el host puede alcanzar `127.0.0.1:8333`. Si el proxy corre en contenedor, conéctalo solo a la red de entrada de S3 mediante un override y usa el servicio `s3:8333` como destino, o emplea un endpoint privado del host alcanzable desde el proxy. Un proxy en contenedor tiene su propio loopback. Mantén los servicios internos en `backend` y evita publicar puertos gRPC. Configura `SEAWEEDFS_S3_EXTERNAL_URL=https://s3.example.test` con tu endpoint real, conserva el host, la ruta y la consulta originales para SigV4 y prueba cargas, descargas y URLs prefirmadas. [Proxy S3 NGINX](https://github.com/seaweedfs/seaweedfs/wiki/S3-Nginx-Proxy) · [Servicios HTTP de Traefik](https://doc.traefik.io/traefik/reference/routing-configuration/http/load-balancing/service/)

Ejemplo para el proveedor de archivos de Traefik en el host, con un entrypoint TLS ya configurado:

```yaml
http:
  routers:
    seaweedfs:
      rule: 'Host(`s3.example.test`)'
      entryPoints: [websecure]
      service: seaweedfs
      tls: {}
  services:
    seaweedfs:
      loadBalancer:
        passHostHeader: true
        servers:
          - url: http://127.0.0.1:8333
```

Ejemplo de ubicación NGINX dentro de un servidor HTTPS configurado por el operador:

```nginx
location / {
    proxy_pass http://127.0.0.1:8333;
    proxy_http_version 1.1;
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-Host $http_host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_request_buffering off;
}
```

Ajusta en el proxy el tamaño permitido y sus tiempos de espera al tamaño de objetos. Si publicas fuera de localhost con `SEAWEEDFS_S3_BIND`, restringe el acceso al endpoint y utiliza HTTPS delante de S3.

## Podman y SELinux

El proyecto usa redes, volúmenes y configuración Compose, y prescinde del socket Docker dentro de los contenedores. Una futura migración debe comprobar el proveedor que ejecute `podman compose`, la interpretación de `extends`, redes privadas, bind mounts y la política de reinicio de ese proveedor. La ejecución con Podman no forma parte de la validación Docker.

- En rootless o con `userns-remap`, determina el UID/GID del host que se corresponde con `65532:65532`. En Podman revisa `podman unshare cat /proc/self/uid_map` y `gid_map` o el mapeo efectivo si usas `keep-id`. Aplica el mapeo a datos e identidades. Prueba la inicialización de volúmenes vacíos con ese proveedor.
- En SELinux enforcing, etiqueta solo los archivos y subdirectorios que se van a montar. `:Z` asigna una etiqueta privada y `:z` una compartida. En Docker Compose, el bind con `create_host_path: false` usa la API estricta de montaje y no se debe asumir que `:Z` se aplique a la vez. Prepara la etiqueta de los archivos dedicados según la política del host y comprueba el acceso del contenedor. Reaplica la etiqueta necesaria al reemplazar el archivo de identidades. [Bind mounts de Docker](https://docs.docker.com/engine/storage/bind-mounts/) · [UID y etiquetas en Podman](https://docs.podman.io/en/latest/markdown/podman-run.1.html)
- Docker usa el driver de logs `local`. Si tu proveedor Podman no lo admite, usa un override con un driver y una política de retención compatibles. Verifica también el arranque tras reiniciar el motor y el rechazo ante un origen de bind ausente.

<a id="migracion-y-copias-de-seguridad"></a>

## Migración y copias de seguridad

La instalación anterior reúne los datos en `seaweedfs-data`; este Compose usa volúmenes distintos. Para migrar, conserva la revisión anterior y sus credenciales, detén escrituras, realiza una copia consistente y levanta el despliegue nuevo con otro nombre de proyecto y puerto. Migra con un cliente S3 o con una restauración de metadatos y chunks ensayada en aislamiento. Una copia S3 de los objetos actuales puede requerir pasos adicionales para históricos, políticas, ACL y configuración de buckets. Verifica recuentos, contenido y permisos antes de cambiar consumidores. Conserva el nombre del proyecto nuevo al hacer el corte, ya que el nombre influye en los volúmenes gestionados por Compose.

Detén el servicio para copiar de forma consistente los datos del master, del filer y de todos los servidores de volúmenes. Conserva propietarios y permisos, el JSON de identidades por separado, la configuración y el digest. Guarda la copia fuera del host y prueba una restauración a volúmenes vacíos en otro proyecto. Antes de cambiar el digest, verifica también la compatibilidad de los datos.

<a id="licencias-y-redistribucion"></a>

## Licencias y redistribución

SeaweedFS 4.58 y la variante DHI Community referenciada se ofrecen bajo Apache-2.0. El repositorio de JFStack publica un manifiesto que descarga la imagen desde `dhi.io` mediante una cuenta Docker. Si en el futuro se distribuye una copia de la imagen o de código licenciado, revisa el SBOM y las licencias de los paquetes incluidos, conserva los avisos y archivos de licencia aplicables y comprueba los requisitos de Apache-2.0, sección 4. Las condiciones del registro y de las variantes comerciales se consultan por separado. [Licencia de SeaweedFS 4.58](https://github.com/seaweedfs/seaweedfs/blob/4.58/LICENSE) · [Docker Hardened Images](https://docs.docker.com/dhi/) · [Distribución bajo Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0)

El repositorio de JFStack carece de una licencia propia declarada. La licencia de la imagen o de SeaweedFS no concede derechos sobre los scripts y la configuración propios de JFStack. La reutilización y redistribución de esos archivos requieren que JFStack declare la licencia correspondiente. [Licencias de repositorios en GitHub](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)

## Verificación · 2026-12-17

- En la revisión final, Docker Compose 5.7 validó el manifiesto base y los archivos adicionales. `python3 -m unittest discover -s tests -v` comprueba la inicialización de credenciales, los permisos del archivo y el rechazo de identidades, claves o acciones inválidas. Los scripts Bash y PowerShell comparten la misma comprobación.
- Gitleaks 8.30.1 revisó el historial y los archivos destinados a publicación. La revisión de rutas y dominios confirmó el uso de ejemplos genéricos y la exclusión de la configuración local.
- En la validación anterior, el binario oficial 4.58 en un entorno de prueba aislado superó las operaciones S3 firmadas, el rechazo de acceso sin firma, la lectura después de recrear los cuatro contenedores y la colocación `001` en dos servidores. Docker rechazó el arranque de un contenedor existente tras retirar el origen del bind mount.
- En la revisión final, `docker compose pull` con el digest DHI devolvió `401 Unauthorized`. La aceptación completa exige descargar y arrancar la imagen exacta, repetir las pruebas S3 y comprobar el reinicio del host con el montaje real. Queda pendiente la validación con el proveedor Podman que se elija.
