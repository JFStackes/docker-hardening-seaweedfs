# SeaweedFS with Docker Hardened Images

[Documentación en español](docs/README.es.md) · [Storage, S3, replication and operations](docs/deploy/README.md) · [Licensing](docs/deploy/README.md#licencias-y-redistribucion)

A reusable Docker Compose deployment of SeaweedFS 4.58 on Debian 13. The master, volume server, filer and S3 gateway all use the same [Docker Hardened Image pinned by digest](https://hub.docker.com/hardened-images/catalog/dhi/seaweedfs/images/seaweedfs%2Fdebian-13%2F4/sha256-9921bc8e3f8d5ec259c2f4b008a9cc8b68bd7a72938b06b88d0e7dd804491d54/specifications). The default deployment uses one volume server, replication policy `000` and separate Docker-managed volumes for master metadata, filer LevelDB2 and object chunks. Only S3 is published, at `http://127.0.0.1:8333` by default.

## Start

Use Docker Engine 28 or newer, Docker Compose v2 or newer and Linux containers. Bootstrap and preflight use Python 3.8 or newer on the host. Linux credential bootstrap uses `setfacl` from the `acl` package when the container reader and file owner have different host UIDs. Use a Linux filesystem, including WSL when operating from Windows.

Run from the repository root:

```sh
cp .env.example .env
python3 scripts/configure.py init
docker login dhi.io
docker compose pull
./deploy.sh start
curl --fail http://127.0.0.1:8333/readyz
```

Copy `.env.example` only on first setup. The bootstrap creates `config/s3.json` with a generated administrator key and never overwrites an existing file. Create buckets explicitly using a configured S3 client. On PowerShell, use `Copy-Item .env.example .env`, `./deploy.ps1 start` and `curl.exe` where installed. See the [runbook](docs/deploy/README.md) for user namespace and SELinux permissions, scoped S3 identities, monitoring, external disks and proxy examples.

## Extend

- Select `compose.volume-2.yml` alongside `docker-compose.yml` in `COMPOSE_FILE` for a second volume server with separate storage. Set `SEAWEEDFS_REPLICATION=001` to place two copies in the same rack. Two containers on one host still share that host's failure domain.
- Select `compose.storage.yml` for a local directory, dedicated disk or a mounted iSCSI filesystem. With a dedicated mount, use an existing child directory and keep the underlying mount point empty. The preflight checks the declared mount, and Docker refuses to start the container if the child directory is absent.
- Existing all-in-one installations require an explicit migration. See [migration and backups](docs/deploy/README.md#migracion-y-copias-de-seguridad) before starting against an existing project.

## Deployment decision · 2026-12-17

The [upstream 4.58 Compose example](https://github.com/seaweedfs/seaweedfs/blob/4.58/docker/seaweedfs-compose.yml) establishes the service boundaries and connection flags. This project reuses those standalone SeaweedFS commands, the existing DHI digest and the deployment wrappers. It uses Compose networking and volumes, host-only Python standard library checks, and native SeaweedFS CLI diagnostics. The DHI build identifies Apache-2.0 and UID/GID 65532. Review the image contract and the recovery procedure when changing the digest or metadata topology.
