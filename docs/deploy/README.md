# Operación de SeaweedFS

[Inicio rápido en español](../README.es.md) · [English quick start](../../README.md)

Tras la primera configuración, los scripts usan el mismo Compose y el mismo `.env` que los comandos ejecutados en la raíz. En Bash usa `./deploy.sh <acción>` y en PowerShell `./deploy.ps1 <acción>`.

| Acción | Comando equivalente | Efecto |
| --- | --- | --- |
| `build` | `docker compose build` | La imagen ya está construida. Se descarga con `docker compose pull`. |
| `start` | `docker compose up -d --build` | Crea, inicia o actualiza el contenedor. |
| `stop` | `docker compose stop` | Detiene el servicio y conserva el contenedor y los datos. |
| `restart` | `docker compose restart` | Reinicia el contenedor existente. |
| `status` / `ps` | `docker compose ps` | Muestra el estado y el puerto publicado. |
| `logs` | `docker compose logs --follow --tail=100` | Sigue los registros desde las últimas 100 líneas. |
| `delete` | `docker compose down --rmi local --remove-orphans` | Retira los contenedores y la red del proyecto y conserva el volumen, `.env` y la imagen descargada. |

## Comprobar el acceso y la persistencia

Con AWS CLI, ejecuta `aws configure --profile seaweedfs` e introduce las dos claves de `.env` y una región como `us-east-1`. Usa un nombre de bucket nuevo si `seaweedfs-smoke` ya existe y sustituye el puerto si lo cambiaste.

```sh
endpoint=http://127.0.0.1:8333
aws --profile seaweedfs --endpoint-url "$endpoint" s3 mb s3://seaweedfs-smoke
aws --profile seaweedfs --endpoint-url "$endpoint" s3 cp README.md s3://seaweedfs-smoke/check.txt
docker compose up -d --force-recreate
curl --fail "$endpoint/readyz"
aws --profile seaweedfs --endpoint-url "$endpoint" s3 cp s3://seaweedfs-smoke/check.txt -
aws --no-sign-request --endpoint-url "$endpoint" s3 ls
```

Si `/readyz` devuelve un error durante el arranque, repite la comprobación hasta obtener HTTP 200. La descarga debe devolver el README y la última llamada, sin firma, debe recibir acceso denegado.

## Credenciales, datos y actualizaciones

- `.env` contiene la configuración local. Las variables del shell con los mismos nombres tienen prioridad. Usa `docker compose config --quiet` para validar, ya que el modelo resuelto y la inspección del contenedor incluyen las credenciales de administrador. Para rotarlas, actualiza `.env`, ejecuta `docker compose up -d` y actualiza los clientes.
- El volumen `seaweedfs-data` contiene los datos de volumen, la información del master y los metadatos LevelDB2 en `metadata/`. Para una copia consistente, detén el servicio y archiva el volumen completo con sus permisos y propietarios. Guarda `.env` por separado con acceso restringido. Restaura en un volumen vacío y valida la lectura de objetos en un proyecto aislado antes de sustituir el volumen activo.
- Antes de cambiar el digest, conserva una copia del volumen y del Compose vigente. Verifica el usuario, el directorio de datos y la compatibilidad con los metadatos existentes. Una reversión que requiera restaurar la copia pierde las escrituras posteriores a esa copia.
- Si la descarga devuelve `unauthorized`, inicia sesión con `docker login dhi.io` y vuelve a ejecutar `docker compose pull`. Si el puerto está ocupado, cambia `SEAWEEDFS_S3_PORT`. Para errores de arranque, consulta `docker compose ps -a` y `docker compose logs --tail=100 seaweedfs`.

## Verificación · 2026-12-17

- `docker compose config --quiet` validó el manifiesto con credenciales de prueba y rechazó las claves vacías. Se comprobó también que Bash y PowerShell lanzan los mismos comandos desde la raíz.
- En un proyecto aislado, el binario oficial de SeaweedFS 4.58 ejecutado como UID 65532 superó la prueba de disponibilidad, creación de bucket, escritura y lectura S3, rechazo de peticiones sin firma y persistencia tras retirar y recrear el contenedor.
- La prueba con la imagen DHI del manifiesto sigue pendiente. `docker compose pull` devolvió `401 Unauthorized` por falta de una sesión autenticada en `dhi.io`.
