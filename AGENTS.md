# Project instructions

- Start with [README.md](README.md) and the affected files. The [Spanish README](docs/README.es.md) mirrors the operator quick start. The [runbook](docs/deploy/README.md) owns lifecycle and recovery commands.
- `docker-compose.yml` owns the service, image digest, network exposure and storage. Preserve the digest, volume and loopback binding unless the requested change affects them. Update `.env.example` with configuration changes and keep real credentials in the ignored `.env`.
- Keep `deploy.sh` and `deploy.ps1` equivalent. `delete` removes project containers and networks while preserving data and configuration.
- Validate Compose with `docker compose config --quiet` using disposable credentials. For runtime changes, use an isolated Compose project and verify readiness, signed and unsigned S3 calls, and object survival after container recreation. Record which checks ran and any blockers. Inspect the error before retrying and keep live credentials out of output.
