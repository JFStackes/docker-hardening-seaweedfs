#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

case "${1:-}" in
  init) shift; exec python3 scripts/configure.py init "$@" ;;
  build) exec docker compose build ;;
  check) exec python3 scripts/configure.py check ;;
  start) python3 scripts/configure.py check --nginx-syntax && exec docker compose up -d --no-build ;;
  stop) exec docker compose stop ;;
  restart) python3 scripts/configure.py check && exec docker compose restart ;;
  status|ps) exec docker compose ps ;;
  logs) exec docker compose logs --follow --tail=100 ;;
  delete) exec docker compose --profile '*' down --rmi local --remove-orphans ;;
  *) printf 'Usage: %s {init|check|build|start|stop|restart|status|ps|logs|delete}\n' "$0" >&2; exit 2 ;;
esac
