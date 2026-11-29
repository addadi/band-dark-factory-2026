#!/bin/sh
# usage: run.sh <base-url> [ids...]   ids = test ids / id prefixes (S6.3) / sections (S6) / slices (A1 B1 A2 B2 B3 A3 A4)
# env: RESTART_CMD = command that kill -9s and restarts the service on the same port (enables S2 restart tests)
DIR=$(cd "$(dirname "$0")" && pwd)
exec python3 "$DIR/runner.py" "$@"
