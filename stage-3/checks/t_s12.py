from runner import test
from lib import *
import os, subprocess, sys

KICK = "/home/guy/src/tlv-buildathon-2026"
STAGE = int(os.environ.get("STAGE", "2"))
SCRIPT = r'''
import sys
sys.path.insert(0, "%s/challenges/dispatch/test")
from world import make_day, World, Http
url, seed, orders, couriers = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
day = make_day(seed, stage=%d, orders=orders, couriers=couriers)
res = World(day, Http(url), stage=%d).play()
print("OK orders=%%d refused=%%d calls=%%d" %% (len(res.orders), res.refused, res.calls))
''' % (KICK, STAGE, STAGE)

@test("S12.1-simulator-days", "§1/§2/§9 judges' simulator (black box) plays held-out-kind days against the service: no spec rule broken, no answer after 1 s, nothing that differs from what the simulator saw")
def _(s):
    py = KICK + "/.venv/bin/python"
    if not os.path.exists(py): raise Skip("kickoff .venv not available")
    for seed, o, c in [(11, 40, 6), (12, 150, 15), (13, 300, 30)]:
        p = subprocess.run([py, "-I", "-c", SCRIPT, s.base_url, str(seed), str(o), str(c)], capture_output=True, text=True, timeout=600)
        check(p.returncode == 0 and "OK" in p.stdout, "simulator day seed=%d orders=%d couriers=%d failed:\n%s" % (seed, o, c, (p.stdout + p.stderr)[-800:]))
