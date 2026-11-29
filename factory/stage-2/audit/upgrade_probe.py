#!/usr/bin/env python3
"""Upgrade path: accepted stage-1 build (git archive 5c2b1d3, python3.12) -> export -> import into stage 2 -> replay keys byte for byte -> continue the day.
usage: upgrade_probe.py <stage-2 dir (committed rev worktree)/stage-2>   Starts both services itself on :19540 / :19541; stops them."""
import json, os, subprocess, sys, time, shutil, tempfile, copy
sys.path.insert(0, os.path.dirname(__file__))
from s2lib import *
S2 = sys.argv[1]; REPO = "/var/tmp/band-v7/result"
tmp = tempfile.mkdtemp(dir="/var/tmp/dx-auditor")
subprocess.run("git -C %s archive 5c2b1d3265c9b1f81c399a2fab3b468592eedf9d stage-1 | tar -x -C %s" % (REPO, tmp), shell=True, check=True)
procs = []
def start(d, port, data):
    p = subprocess.Popen(["/usr/bin/python3.12", "-m", "app.server"], cwd=d, env=dict(PATH=os.environ["PATH"], PORT=str(port), DATA_DIR=data, PYTHONDONTWRITEBYTECODE="1"),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); procs.append(p)
    call = mk("http://127.0.0.1:%d" % port)
    for _ in range(100):
        try:
            if call("GET", "/health")[0] == 200: return call
        except Exception: time.sleep(0.1)
    raise SystemExit("service did not start")
R = []
def check(name, cond, detail=""):
    R.append(cond); print(("PASS " if cond else "FAIL ") + name + ("" if cond else " :: " + str(detail)[:400]))
try:
    c1 = start(tmp + "/stage-1", 19540, tmp + "/d1")
    c2 = start(S2, 19541, tmp + "/d2")
    W = {"restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600},
                         {"restaurant_id": "rf", "location": {"x": 399, "y": 399}, "prep_seconds": 0}],
         "couriers": [{"courier_id": "c%d" % i, "location": {"x": 10 + i, "y": 12}, "token": "tc%d" % i} for i in range(3)],
         "customers": [{"customer_id": "u1", "token": "tu1"}], "ops_token": "tops"}
    c1("POST", "/_test/reset", W)
    sent = []  # (method, path, body, token, key, status, rawbytes)
    def go(method, path, body, tok, key):
        s, t = c1(method, path, body, tok, key, rawresp=True); sent.append((method, path, body, tok, key, s, t)); return s, json.loads(t)
    od = {}
    for i, (rid, dr, pr) in enumerate([("r1", {"x": 20, "y": 14}, 9000), ("r1", {"x": 22, "y": 15}, 8000), ("r1", {"x": 25, "y": 12}, 7000), ("r1", {"x": 30, "y": 12}, 6500)]):
        s, j = go("POST", "/orders", {"restaurant_id": rid, "dropoff": dr, "price": pr, "at": 100 + i}, "tu1", "up%d" % i)
        if s == 201: od[j["order"]["order_id"]] = j["order"]
    s, j = go("POST", "/orders", {"restaurant_id": "rf", "dropoff": {"x": 0, "y": 0}, "price": 1000, "at": 110}, "tu1", "up-refused")
    check("stage-1 refusal produced for the probe", s == 409, (s, j))
    go("POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 20, "y": 14}, "price": 9000, "at": 100}, "tu1", "up0")  # replay inside stage 1
    go("POST", "/ticks", {"at": 200}, "tops", "up-t1")
    go("POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 50, "y": 50}, "price": 5000, "at": 190}, "tu1", "up-stale")  # stale_time stored
    # courier c? picks up its order at ready time
    _, cs = c1("GET", "/couriers/c0", token="tc0")
    picked = None
    for cid in ("c0", "c1", "c2"):
        _, c = c1("GET", "/couriers/" + cid, token="t" + cid.replace("c", "c"))
        if c["order_id"]:
            o = od[c["order_id"]]
            at = max(o["ready_at"], 700)
            s, j = go("POST", "/couriers/%s/reports" % cid, {"event": "picked_up", "order_id": c["order_id"], "at": at}, "t" + cid, "up-pu-" + cid)
            if s == 200 and picked is None: picked = (cid, c["order_id"], at)
    _, doc = c1("GET", "/_test/export")
    states = {cid: c1("GET", "/couriers/" + cid, token="tops")[1] for cid in ("c0", "c1", "c2")}
    ord_list = c1("GET", "/orders?limit=200", token="tops")[1]
    sum1 = c1("GET", "/summary", token="tops")[1]
    held = sum(1 for c in states.values() if c["order_id"])
    check("stage-1 day has held orders at export", held >= 2, states)
    # ---- into stage 2
    s = c2("POST", "/_test/import", doc)[0]
    check("stage-2 imports stage-1 document -> 204", s == 204, s)
    tam = copy.deepcopy(doc); tam["checksum"] = "0" * 64
    check("tampered stage-1 document -> 422", c2("POST", "/_test/import", tam)[0] == 422)
    check("state intact after the rejected import", c2("GET", "/summary", token="tops")[1] == sum1)
    _, cs2 = c2("GET", "/couriers", token="tops")
    byid = {c["courier_id"]: c for c in cs2["couriers"]}
    ok = True
    for cid, c1s in states.items():
        c = byid[cid]; oid = c1s["order_id"]
        exp_route = []
        if oid:
            exp_route = [{"order_id": oid, "action": "dropoff"}] if c1s["status"] == "to_dropoff" else [{"order_id": oid, "action": "pickup"}, {"order_id": oid, "action": "dropoff"}]
        if not (c["capacity"] == 1 and c["route"] == exp_route and c["order_ids"] == ([oid] if oid else []) and c["status"] == c1s["status"]
                and c["order_id"] == oid and c["location"] == c1s["location"] and c["delivered_count"] == c1s["delivered_count"]):
            ok = False; print("   courier mismatch", cid, c, c1s)
    check("upgraded couriers: capacity 1, route = pickup+dropoff / dropoff, same status/location/count", ok)
    check("orders and summary identical after upgrade", c2("GET", "/orders?limit=200", token="tops")[1] == ord_list and c2("GET", "/summary", token="tops")[1] == sum1)
    # replay every stage-1 request byte for byte
    bad = 0
    for (m, p, b, tok, k, st, raw) in sent:
        s2, raw2 = c2(m, p, b, tok, k, rawresp=True)
        if s2 != st or raw2 != raw:
            bad += 1; print("   replay differs", m, p, k, st, s2, raw[:80], raw2[:80])
    check("every stage-1 request repeated: status and bytes identical (%d requests, incl. refusal, stale_time, replay)" % len(sent), bad == 0)
    s, j = c2("POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 20, "y": 14}, "price": 9100, "at": 100}, "tu1", "up0")
    check("same key different body -> 409 reuse (after upgrade)", s == 409 and json.loads(j)["error"]["code"] == "idempotency_key_reuse" if isinstance(j, bytes) else s == 409)
    # ---- continue the day in stage 2 following routes
    rest = {r["restaurant_id"]: r["location"] for r in W["restaurants"]}
    loc = {cid: states[cid]["location"] for cid in states}
    now = 1500; delivered = []
    for rnd in range(30):
        _, cs2 = c2("GET", "/couriers", token="tops")
        act = [c for c in cs2["couriers"] if c["route"]]
        if not act: break
        c = act[0]; st = c["route"][0]; o = c2("GET", "/orders/" + st["order_id"], token="tops")[1]
        ev = "picked_up" if st["action"] == "pickup" else "delivered"
        if ev == "picked_up": now = max(now, o["ready_at"])
        now += 30
        s, j = c2("POST", "/couriers/%s/reports" % c["courier_id"], {"event": ev, "order_id": st["order_id"], "at": now}, "t" + c["courier_id"], "c-%d" % rnd)
        if s != 200: check("continued report accepted", False, (s, j)); break
        if ev == "delivered": delivered.append(st["order_id"])
    check("day continues: stage-2 reports for in-flight orders accepted and routes drained", len(delivered) >= 2, delivered)
    s, led = c2("GET", "/ledger?limit=200", token="tops")
    ok = True
    for e in led["entries"]:
        if e["order_id"] in delivered:
            o = c2("GET", "/orders/" + e["order_id"], token="tops")[1]
            rs, cr, ps = split(o["price"], rest[o["restaurant_id"]], o["dropoff"], 10 * blocks(rest[o["restaurant_id"]], o["dropoff"]))
            if (e["restaurant"], e["courier"], e["platform"]) != (rs, cr, ps): ok = False; print("   pay mismatch", e, (rs, cr, ps))
    check("continued orders paid 10*blocks restaurant->dropoff (single order on board)", ok)
    s, j = c2("POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 21, "y": 13}, "price": 9000, "at": now + 10}, "tu1", "up-new")
    check("new order after upgrade answered 201/409 with routes", s in (201, 409) and (s == 409 or "routes" in j), (s, j))
    s, j = c2("GET", "/summary?as_of=150", token="tops")
    check("as_of works on upgraded day", s == 200 and j["at"] == 150, (s, j))
finally:
    for p in procs: p.terminate()
    time.sleep(0.3); shutil.rmtree(tmp, ignore_errors=True)
print("SUMMARY pass=%d fail=%d" % (sum(R), len(R) - sum(R))); sys.exit(0 if all(R) else 1)
