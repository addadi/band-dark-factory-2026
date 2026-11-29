#!/bin/sh
# usage: run_docker.sh <stage-dir> <port> [ids...]   builds the image from <stage-dir>, starts it, runs the suite with kill -9 restarts, removes the container.
# Hold the machine lock for the whole run:  flock -o /var/tmp/band-v7/../band-heavy-dx.lock ... (see Band rules: /var/tmp/band-heavy-dx.lock)
set -u
STAGE=$1; PORT=$2; shift 2
DIR=$(cd "$(dirname "$0")" && pwd)
NAME=dx-tester-$PORT
IMG=dx-tester-img-$PORT
docker build -q -t $IMG "$STAGE" >/dev/null || { echo "build failed"; exit 2; }
docker rm -f $NAME >/dev/null 2>&1
docker run -d --name $NAME -e PORT=$PORT -p $PORT:$PORT $IMG >/dev/null || exit 2
trap 'docker rm -f $NAME >/dev/null 2>&1; docker rmi $IMG >/dev/null 2>&1' EXIT
for i in $(seq 1 120); do curl -sf localhost:$PORT/health >/dev/null && break; sleep 0.5; done
RESTART_CMD="docker kill -s KILL $NAME && docker start $NAME" "$DIR/run.sh" http://127.0.0.1:$PORT "$@"
