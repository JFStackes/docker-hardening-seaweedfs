# SeaweedFS with Docker Hardened Images

[Documentación en español](docs/README.es.md) · [Storage, S3, replication and operations](docs/deploy/README.md) · [Licensing](docs/deploy/README.md#licencias-y-redistribucion)

A reusable Docker Compose deployment of SeaweedFS 4.58 on Debian 13. The master, volume server, filer and S3 gateway use the same [Docker Hardened Image pinned by digest](https://hub.docker.com/hardened-images/catalog/dhi/seaweedfs/images/seaweedfs%2Fdebian-13%2F4/sha256-9921bc8e3f8d5ec259c2f4b008a9cc8b68bd7a72938b06b88d0e7dd804491d54/specifications). The default deployment uses one volume server, replication policy `000` and separate bind mounts under `./storage/`. It publishes S3 at `http://127.0.0.1:8333`. The optional Nginx profile adds HTTPS at `https://127.0.0.1:443` by default.

## Start

Use Docker Engine 28 or newer, Docker Compose v2 or newer, Linux containers, Python 3.8 or newer and the `acl` package for `setfacl` and `getfacl`. Use a Linux filesystem, including WSL when operating from Windows.

### Without Nginx

Run these commands from the repository root. Copy `.env.example` only during first setup.

```sh
cp .env.example .env
./deploy.sh init
./deploy.sh check
./deploy.sh start
curl --fail http://127.0.0.1:8333/readyz
```

`init` prepares active local storage, `config/s3.json` and `config/security.toml`, preserving existing data and keys. Before `start`, sign in to DHI if the pinned image is missing, or [import the images offline](docs/deploy/README.md#imágenes-sin-conexión). In PowerShell, use `Copy-Item .env.example .env` and the same actions with `./deploy.ps1`. Create buckets explicitly using a configured [AWS CLI profile](docs/deploy/README.md#s3-e-identidades).

### With Nginx and HTTPS

Set `COMPOSE_PROFILES=nginx` in `.env` and install `config/tls/server.crt` and `config/tls/server.key` before `init`. Use a certificate whose SAN matches the hostname or IP your clients use. Follow the [TLS runbook](docs/deploy/README.md#https-con-nginx) for self-signed certificates, CA-issued certificates, client trust with `AWS_CA_BUNDLE` and renewal. Then run `init`, `check` and `start` as above. Pass the self-signed certificate for `127.0.0.1` to `curl` to verify HTTPS.

```sh
curl --fail --cacert config/tls/server.crt https://127.0.0.1/readyz
```

### Images

The pinned SeaweedFS digest for `linux/amd64` is available in the DHI Community catalog under Apache-2.0. Sign in with a free Docker account and a personal access token with read permission when downloading it for the first time. The Nginx profile uses the official NGINX Unprivileged Alpine image pinned to stable version 1.30.9 and its digest. [DHI authentication](https://docs.docker.com/dhi/how-to/use/) · [NGINX image package](https://github.com/nginx/docker-nginx-unprivileged/pkgs/container/nginx-unprivileged)

```sh
docker login dhi.io
docker compose pull --policy missing
```

`start` uses cached images and pulls missing images. The explicit pull above is optional. If DHI returns `401 Unauthorized`, check the login for the pinned digest on the deployment host.

## Configure

| `COMPOSE_PROFILES` | Services added to the base stack |
| --- | --- |
| Empty (default) | — |
| `volume-2` | Second volume server |
| `nginx` | HTTPS proxy |
| `volume-2,nginx` | Second volume server and HTTPS proxy |

- With `volume-2` active, set `SEAWEEDFS_REPLICATION=001` for two copies in the same rack. Both servers share a host failure domain when they run on one host.
- Set storage paths and their dedicated mount points in `.env`. The [runbook](docs/deploy/README.md) describes the mount guard and migration from earlier data layouts.
- Set `NGINX_BIND` and `NGINX_HTTPS_PORT` to change the HTTPS listener. Set `SEAWEEDFS_S3_PORT` to change the direct HTTP port.
- The [runbook](docs/deploy/README.md#jwt-interno-y-cifrado) describes the scope of the internal JWT and the default storage behavior without SSE-S3.

## Deployment decision · 2026-12-17

The [upstream 4.58 Compose example](https://github.com/seaweedfs/seaweedfs/blob/4.58/docker/seaweedfs-compose.yml) establishes the service boundaries and connection flags. This project reuses those standalone SeaweedFS commands, the existing DHI digest and the deployment wrappers. It uses Compose networking and bind mounts, host-only Python standard library checks, and native SeaweedFS CLI diagnostics. The DHI build identifies Apache-2.0 and UID/GID 65532. Review the image contract and the recovery procedure when changing the digest or metadata topology.
