#!/usr/bin/env bash
# A repeatable local exercise. It does not publish, push or modify a remote.
set -euo pipefail
cd "$(dirname "$0")/.."

for tool in docker python3; do
    command -v "$tool" >/dev/null || { echo "Install $tool first." >&2; exit 1; }
done
docker compose version
if ! docker info >/dev/null 2>&1; then
    echo "Start Docker Desktop or Docker Engine, then run this script again." >&2
    exit 1
fi
docker compose config --quiet
export ENABLE_DEMO_ERRORS=1
trap 'docker compose ps; docker compose logs --no-color --tail 15' ERR
docker compose up -d --build --wait --wait-timeout 240
docker compose ps
python3 scripts/verify.py --demo-errors --rounds "${1:-5}"
printf '\nOpen Grafana at http://127.0.0.1:3000/d/unit-converter/unit-converter\n'
printf 'Check Prometheus at http://127.0.0.1:9090/targets\n'
printf 'The local demo is still running with controlled errors enabled.\n'
printf 'Run docker compose down when you finish.\n'
