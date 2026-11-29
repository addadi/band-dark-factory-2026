#!/bin/bash
# usage: flock -o /var/tmp/band-heavy-dx.lock timeout 1800 light.sh <rev>   (run from anywhere)
# builds the committed rev in its own worktree, runs probes (incl. kill -9 restart), then the scenario; stops what it started.
set -u
REV=$1; A=/var/tmp/dx-auditor; WT=$A/wt-${REV:0:12}; HPORT=${AUD_PORT:-19500}; NAME=dx-auditor-s1-${REV:0:8}; VOL=$A/vol-${REV:0:8}
AUD=/var/tmp/band-v7/result/factory/stage-1/audit
[ -d $WT ] || git -C /var/tmp/band-v7/result worktree add --detach $WT $REV >/dev/null 2>&1
cleanup(){ docker rm -f $NAME >/dev/null 2>&1; rm -rf $VOL; }
trap cleanup EXIT
docker build -q -t $NAME $WT/stage-1 >/dev/null || { echo "BUILD FAILED"; exit 2; }
mkdir -p $VOL
docker run -d --name $NAME -e PORT=8080 -p $HPORT:8080 -v $VOL:/data $NAME >/dev/null
for i in $(seq 60); do curl -sf localhost:$HPORT/health >/dev/null && break; sleep 1; done
python3 -I $AUD/probe.py http://127.0.0.1:$HPORT --restart-cmd "docker kill -s KILL $NAME >/dev/null; docker start $NAME >/dev/null"
echo "probe exit $?"
[ "${SCENARIO:-1}" = 1 ] && /home/guy/src/tlv-buildathon-2026/.venv/bin/python $AUD/scenario.py http://127.0.0.1:$HPORT 7 ${ORDERS:-300} ${COURIERS:-30}
