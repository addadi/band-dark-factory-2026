#!/bin/bash
# THE FINAL ISOLATED RUN.  usage: flock -o /var/tmp/band-heavy-dx.lock timeout 1800 final.sh <40-char rev>
# (1) official checks isolated  (2) Tester suite from a clean worktree (cmd in TESTER_CMD) (3) scenario against the Optimizer value
set -u
REV=$1; A=/var/tmp/dx-auditor; WT=$A/final-$REV; OUT=$A/checks/final-${REV:0:12}
git -C /var/tmp/band-v7/result worktree add --detach $WT $REV >/dev/null 2>&1 || { echo "worktree failed"; exit 2; }
cd /home/guy/src/tlv-buildathon-2026 && .venv/bin/python -m harness run --track dispatch --repo $WT --stage 1 --mode isolated --out $OUT 2>&1 | tail -40
echo "--- last two lines above must read: highest contiguous stage 1 / claimed stage 1"
