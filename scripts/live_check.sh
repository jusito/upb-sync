#!/bin/sh
# Ein F-Quelllauf; Compose-Orchestrierung darunter, sichere Berichtsbildung im Paket.
set -eu

repo=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
# Nur der vertrauenswürdige Paketcode; keine Bibliotheks-/Interpreter-Rohausgabe.
export PYTHONPATH="$repo/src"
if ! python=$(uv --offline python find 3.14 2>/dev/null); then
    printf '%s\n' '{"vollstaendig":false,"fehler":["ungueltiger_aufruf"]}'
    exit 4
fi
exec "$python" -P "$repo/scripts/live_check.py" "$@" 2>/dev/null
