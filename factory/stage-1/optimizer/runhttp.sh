#!/bin/sh
# usage: runhttp.sh <rev> <set> [policy: start|opt]  — host service from a worktree of <rev> on :19600, plays the set over HTTP.
set -e
REV=$1; SET=$2; POL=${3:-}
W=/var/tmp/dx-optimizer/wt-$REV
[ -d $W ] || git -C /var/tmp/band-v7/result worktree add --detach $W $REV -q
D=/dev/shm/dx-optimizer-data-$$; rm -rf $D; mkdir -p $D
if [ -n "$POL" ]; then sed -i "s/^POLICY = .*/POLICY = \"$POL\"/" $W/stage-1/app/policy_select.py; fi
cd $W/stage-1 && PORT=19600 DATA_DIR=$D /usr/bin/python3.12 -m app.server > /var/tmp/dx-optimizer/server-$$.log 2>&1 &
PID=$!
for i in $(seq 50); do curl -sf localhost:19600/health >/dev/null && break; sleep 0.2; done
cd /var/tmp/dx-optimizer/lab && /home/guy/src/tlv-buildathon-2026/.venv/bin/python lab.py x $SET --http http://127.0.0.1:19600 || true
kill $PID; wait $PID 2>/dev/null || true
rm -rf $D
[ -z "$POL" ] || git -C $W checkout -q -- stage-1/app/policy_select.py
