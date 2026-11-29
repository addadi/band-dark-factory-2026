#!/bin/bash
# usage: faultrun.sh <stage-1 dir copy>   — runs that copy's app (python3.12, stdlib) on :19510 and the Tester's committed suite against it.
D=$1; P=19510; DATA=$(mktemp -d /var/tmp/dx-auditor/data.XXXX); PIDF=$DATA/pid
SUITE=${SUITE_DIR:-/var/tmp/band-v7/result/stage-1/checks}   # suite is taken from the committed tree, never from the faulted copy
start(){ (cd $D && PORT=$P DATA_DIR=$DATA/d PYTHONDONTWRITEBYTECODE=1 exec /usr/bin/python3.12 -m app.server >$DATA/log 2>&1 & echo $! >$PIDF); for i in $(seq 100); do curl -sf localhost:$P/health >/dev/null && return 0; sleep 0.1; done; return 1; }
export -f start 2>/dev/null
start || { echo "FAIL could not start"; kill $(cat $PIDF) 2>/dev/null; exit 3; }
export RESTART_CMD="kill -9 \$(cat $PIDF); sleep 0.3; cd $D && (PORT=$P DATA_DIR=$DATA/d PYTHONDONTWRITEBYTECODE=1 exec /usr/bin/python3.12 -m app.server >>$DATA/log 2>&1 & echo \$! >$PIDF); for i in \$(seq 100); do curl -sf localhost:$P/health >/dev/null && exit 0; sleep 0.1; done; exit 1"
IDS=("${@:2}"); [ ${#IDS[@]} = 0 ] && IDS=(S2 S3 S4 S5 S6 S7 S9 S10 S11)  # S12 (simulator days, 32 s) excluded from fault runs
sh $SUITE/run.sh http://127.0.0.1:$P "${IDS[@]}"
rc=$?
kill $(cat $PIDF) 2>/dev/null; rm -rf $DATA
exit $rc
