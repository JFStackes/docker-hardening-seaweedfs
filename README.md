# SeaweedFS with Docker Hardened Images

[Documentación en español](docs/README.es.md) · [Deployment and verification](docs/deploy/README.md)

Single-node SeaweedFS 4.58 on Debian 13 using the [Docker Hardened Image pinned by digest](https://hub.docker.com/hardened-images/catalog/dhi/seaweedfs/images/seaweedfs%2Fdebian-13%2F4/sha256-9921bc8e3f8d5ec259c2f4b008a9cc8b68bd7a72938b06b88d0e7dd804491d54/specifications). Master, volume server and filer listen on container loopback. The authenticated S3 endpoint is published at `http://127.0.0.1:8333` by default. The stack is single-node and uses HTTP on the host loopback interface.

## Start

Use Docker Engine with Compose v2 or later, Linux containers and a Docker account with access to `dhi.io`. Run the following from the project directory. On Windows, use `Copy-Item .env.example .env` for the first step.

1. On first setup, run `cp .env.example .env` and restrict access to the file, for example `chmod 600 .env` on Linux. Set `SEAWEEDFS_S3_ACCESS_KEY` and `SEAWEEDFS_S3_SECRET_KEY` to two independently generated values. `openssl rand -hex 20` is one way to generate each value. Set `SEAWEEDFS_S3_PORT` if port 8333 is occupied.
2. Log in, pull the image and start the service.

   ```sh
   docker login dhi.io
   docker compose config --quiet
   docker compose pull
   docker compose up -d
   curl --fail http://127.0.0.1:8333/readyz
   ```

   Use the configured port in the URL. If startup is still in progress, retry the readiness check or inspect `docker compose logs --tail=100 seaweedfs`.

The named volume `seaweedfs-data` stores objects and metadata. The `start`, `stop`, `restart`, `status`, `logs` and `delete` actions are available in `deploy.sh` and `deploy.ps1`. See the [runbook](docs/deploy/README.md) for S3 verification, credential handling and backup scope.

## Deployment decision · 2026-12-17

We adopted the upstream all-in-one `weed server -s3` mode to run a single node with local LevelDB2. Splitting the master, volume server, filer and gateway into separate containers would add service discovery and independent startup requirements. The pinned DHI runtime runs as UID 65532 and provides `/data/filerldb2` with that ownership, so Compose can initialize a named volume directly from the image. The source and image definition identify Apache-2.0. Context7 supplied the SeaweedFS and Compose documentation, and the [SeaweedFS 4.58 source](https://github.com/seaweedfs/seaweedfs/blob/4.58/weed/command/server.go) confirmed the server flags. Revisit this decision if the deployment needs high availability or when changing the pinned digest.
