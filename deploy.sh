#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

case "${1:-}" in
  build) exec docker compose build ;;
  start) exec docker compose up -d --build ;;
  stop) exec docker compose stop ;;
  restart) exec docker compose restart ;;
  status|ps) exec docker compose ps ;;
  logs) exec docker compose logs --follow --tail=100 ;;
  delete) exec docker compose down --rmi local --remove-orphans ;;
  *) printf 'Usage: %s {build|start|stop|restart|status|ps|logs|delete}\n' "$0" >&2; exit 2 ;;
esac
