#!/usr/bin/env bash
# Start the grading worker on the host (not in Docker: it must be able to start sandbox containers).
set -eo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/backend"
source .venv/bin/activate
export PYTHONPATH="$ROOT/backend:$ROOT/worker"
exec arq pf_worker.WorkerSettings