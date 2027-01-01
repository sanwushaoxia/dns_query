#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ $# -eq 0 || "$1" == -* ]]; then
    set -- preview "$@"
fi
case "$(uname -s)" in
    Linux*) exec sh "$ROOT/dns-query" "$@" ;;
    MINGW*|MSYS*|CYGWIN*) exec "$ROOT/dns-query.cmd" "$@" ;;
    *) exec python3 "$ROOT/launch.py" "$@" ;;
esac
