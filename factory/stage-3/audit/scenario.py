#!/usr/bin/env python3
"""python scenario.py <base_url> <seed> <orders> <couriers> [restaurants [customers]]  (kickoff .venv python; black box)
Plays a judged-kind stage-1 day, then prints refused/calls/at and the service's own /summary for comparison with a lab value."""
import sys, json, urllib.request
sys.path.insert(0, "/home/guy/src/tlv-buildathon-2026/challenges/dispatch/test")
import world
url, seed, orders, couriers = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
kw = dict(orders=orders, couriers=couriers)
if len(sys.argv) > 5:
    kw["restaurants"] = int(sys.argv[5])
if len(sys.argv) > 6:
    kw["customers"] = int(sys.argv[6])
day = world.make_day(seed, stage=int(__import__("os").environ.get("STAGE","3")), **kw)
res = world.World(day, world.Http(url), stage=int(__import__("os").environ.get("STAGE","3"))).play()
rq = urllib.request.Request(url + "/summary", headers={"Authorization": "Bearer " + day["reset"]["ops_token"]})
summ = json.load(urllib.request.urlopen(rq))
print("PLAYED seed=%d orders=%d couriers=%d refused=%s calls=%s at=%s" % (seed, orders, couriers, res.refused, res.calls, res.at))
print("SUMMARY", json.dumps(summ))
