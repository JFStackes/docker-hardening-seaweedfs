# Project instructions

- Start with [README.md](README.md) and the affected files. The [Spanish README](docs/README.es.md) mirrors the operator quick start. The [runbook](docs/deploy/README.md) owns lifecycle and recovery commands.
- `docker-compose.yml` owns the base stack, optional volume server and HTTPS proxy, pinned digests, network exposure and default storage. Use .env for profiles and storage paths. Preserve separate persistence, private internal ports and the loopback S3 default.
- Publish configuration settings in `.env.example` and only fictional S3 identities in `config/s3.example.json`. Real S3 identities live in ignored `config/s3.json`.
- Keep `deploy.sh` and `deploy.ps1` equivalent. Their `check` action validates the effective Compose setup. `delete` removes project containers and networks while preserving data and configuration.
- Validate the base and the volume-2 and nginx profile combinations with `docker compose config --quiet`. For runtime changes, use isolated projects and disposable credentials. Check signed and unsigned S3 access, data after recreation and actual placements under the selected replication policy. For storage changes, check behavior when the source is missing. Record which checks ran and any blockers. Inspect the error before retrying and keep live credentials out of output.
