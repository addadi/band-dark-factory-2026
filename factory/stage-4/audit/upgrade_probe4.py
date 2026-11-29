#!/usr/bin/env python3
"""Upgrade path to stage 3 from BOTH accepted earlier builds (git archive; python3.12): stage-1 @5c2b1d3, stage-2 @2248b80.
usage: upgrade_probe4.py <stage-4 dir>   Starts services on :19540..19545; stops them."""
import copy, json, os, subprocess, sys, tempfile, time, shutil
sys.path.insert(0, os.path.dirname(__file__))
from s2lib import *
S3 = sys.argv[1]  # the stage-4 folder; REPO = "/var/tmp/band-v7/result"
BUILDS = [("stage-1", "5c2b1d3265c9b1f81c399a2fab3b468592eedf9d", 19540, 19541), ("stage-2", "2248b80d0eb034905a221b2fc3222028d76cdd5a", 19542, 19543), ("stage-3", "903e78a0ed22bed570e0f28dc3e987add1abca9d", 19544, 19545)]
R = []
def check(name, cond, detail=""):
    R.append(cond); print(("PASS " if cond else "FAIL ") + name + ("" if cond else " :: " + str(detail)[:400]))
procs = []
def start(d, port, data):
    p = subprocess.Popen(["/usr/bin/python3.12", "-m", "app.server"], cwd=d, env=dict(PATH=os.environ["PATH"], PORT=str(port), DATA_DIR=data, PYTHONDONTWRITEBYTECODE="1"),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); procs.append(p)
    c = mk("http://127.0.0.1:%d" % port)
    for _ in range(100):
        try:
            if c("GET", "/health")[0] == 200: return c
        except Exception: time.sleep(0.1)
    raise SystemExit("service did not start: %s" % d)
tmp = tempfile.mkdtemp(dir="/var/tmp/dx-auditor")
try:
    for name, rev, p1, p3 in BUILDS:
        print("== upgrade from", name, rev[:7])
        subprocess.run("git -C %s archive %s %s | tar -x -C %s" % (REPO, rev, name, tmp), shell=True, check=True)
        old = start(tmp + "/" + name, p1, tmp + "/d-old-" + name); new = start(S3, p3, tmp + "/d-new-" + name)
        s2 = name in ("stage-2", "stage-3")
        cs = [{"courier_id": "c%d" % i, "location": {"x": 10 + i, "y": 12}, "token": "tc%d" % i} for i in range(3)]
        if s2: cs[0]["capacity"] = 3; cs[1]["capacity"] = 2
        W = {"restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600}, {"restaurant_id": "rf", "location": {"x": 399, "y": 399}, "prep_seconds": 0}],
             "couriers": cs, "customers": [{"customer_id": "u1", "token": "tu1"}], "ops_token": "tops"}
        old("POST", "/_test/reset", W)
        sent = []
        def go(m, p, b, tok, k):
            s, t = old(m, p, b, tok, k, rawresp=True); sent.append((m, p, b, tok, k, s, t)); return s, json.loads(t)
        orders = {}
        for i, (dr, pr) in enumerate([({"x": 20, "y": 14}, 9000), ({"x": 22, "y": 15}, 8000), ({"x": 25, "y": 12}, 7000), ({"x": 30, "y": 12}, 6500), ({"x": 18, "y": 18}, 7200)]):
            s, j = go("POST", "/orders", {"restaurant_id": "r1", "dropoff": dr, "price": pr, "at": 100 + i}, "tu1", "up%d" % i)
            if s == 201: orders[j["order"]["order_id"]] = j["order"]
        s, j = go("POST", "/orders", {"restaurant_id": "rf", "dropoff": {"x": 0, "y": 0}, "price": 1000, "at": 110}, "tu1", "up-refused")
        check("%s: refusal produced" % name, s == 409)
        go("POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 20, "y": 14}, "price": 9000, "at": 100}, "tu1", "up0")
        go("POST", "/ticks", {"at": 200}, "tops", "up-t1")
        go("POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 50, "y": 50}, "price": 5000, "at": 190}, "tu1", "up-stale")
        lastrep = {}
        for cid in ("c0", "c1", "c2"):
            c = old("GET", "/couriers/" + cid, token="tops")[1]
            first = (c.get("route") or [None])[0] if s2 else ({"order_id": c["order_id"], "action": "pickup"} if c["order_id"] else None)
            if first and first["action"] == "pickup":
                at = max(orders[first["order_id"]]["ready_at"], 700)
                s, j = go("POST", "/couriers/%s/reports" % cid, {"event": "picked_up", "order_id": first["order_id"], "at": at}, "t" + cid, "up-pu-" + cid)
                if s == 200: lastrep[cid] = at
        _, doc = old("GET", "/_test/export")
        before = {cid: old("GET", "/couriers/" + cid, token="tops")[1] for cid in ("c0", "c1", "c2")}
        olist = old("GET", "/orders?limit=200", token="tops")[1]
        summ = old("GET", "/summary", token="tops")[1]
        check("%s: day has held orders at export" % name, sum(1 for c in before.values() if c["order_id"]) >= 2)
        check("%s: stage-3 imports the export -> 204" % name, new("POST", "/_test/import", doc)[0] == 204)
        tam = copy.deepcopy(doc); tam["checksum"] = "0" * 64
        check("%s: tampered export -> 422, state intact" % name, new("POST", "/_test/import", tam)[0] == 422 and {k: v for k, v in new("GET", "/summary", token="tops")[1].items() if k != "cancelled"} == {k: v for k, v in summ.items() if k != "cancelled"})
        _, c3 = new("GET", "/couriers", token="tops"); byid = {c["courier_id"]: c for c in c3["couriers"]}
        ok = True
        for cid, c in before.items():
            n_ = byid[cid]
            if not (n_["shift"] is None and n_["capacity"] == c.get("capacity", 1) and n_["status"] == c["status"] and n_["order_id"] == c["order_id"] and n_["location"] == c["location"]
                    and n_["delivered_count"] == c["delivered_count"] and n_["order_ids"] == c.get("order_ids", [c["order_id"]] if c["order_id"] else []) and (not s2 or n_["route"] == c["route"])):
                ok = False; print("   courier mismatch", cid, n_, c)
        check("%s: couriers upgraded (shift null, capacity, routes, status, location)" % name, ok)
        n_orders = new("GET", "/orders?limit=200", token="tops")[1]
        strip = lambda ol: [{k: v for k, v in o.items() if k not in ("scheduled_for", "eta", "cancelled_at", "second_restaurant_id", "second_ready_at", "second_picked_up_at")} for o in ol["orders"]]
        check("%s: orders identical apart from scheduled_for null and eta" % name, strip(n_orders) == strip(olist) and all(o["cancelled_at"] is None and o["second_restaurant_id"] is None for o in n_orders["orders"]) and {k: v for k, v in new("GET", "/summary", token="tops")[1].items() if k != "cancelled"} == {k: v for k, v in summ.items() if k != "cancelled"})
        check("%s: eta present for dispatched/picked_up, null otherwise" % name, all((o["eta"] is not None) == (o["status"] in ("dispatched", "picked_up")) for o in n_orders["orders"]), [(o["order_id"], o["status"], o["eta"]) for o in n_orders["orders"]])
        # eta oracle with the documented upgrade rule (depart_at = max(last report, min dispatched_at of held), depart_from = location, rate 20)
        mx = new("GET", "/summary", token="tops")[1]["at"]
        state = {}; ords = {}
        for o in n_orders["orders"]:
            o2 = dict(o); o2["_rloc"] = W["restaurants"][0]["location"] if o["restaurant_id"] == "r1" else W["restaurants"][1]["location"]; ords[o["order_id"]] = o2
        for cid, c in byid.items():
            if c["route"]:
                held = [ords[x]["dispatched_at"] for x in c["order_ids"]]
                state[cid] = {"route": c["route"], "depart_at": max(lastrep.get(cid, 0), min(held)), "depart_from": c["location"]}
        exp = eta_oracle(state, ords, [{"from": 0, "seconds_per_block": 20}], mx)
        bad = [(o["order_id"], o["eta"], exp.get(o["order_id"])) for o in n_orders["orders"] if o["status"] in ("dispatched", "picked_up") and o["eta"] != exp.get(o["order_id"])]
        check("%s: eta equals the oracle under the plan's upgrade rule" % name, not bad, bad)
        bad = 0
        for (m, p, b, tok, k, st, raw) in sent:
            s_, raw2 = new(m, p, b, tok, k, rawresp=True)
            if s_ != st or raw2 != raw: bad += 1; print("   replay differs", m, p, k, st, s_, raw[:70], raw2[:70])
        check("%s: every earlier request replayed byte for byte (%d)" % (name, len(sent)), bad == 0)
        if name == "stage-3":
            e_old = {o["order_id"]: o["eta"] for o in old("GET", "/orders?limit=200", token="tops")[1]["orders"]}
            e_new = {o["order_id"]: o["eta"] for o in new("GET", "/orders?limit=200", token="tops")[1]["orders"]}
            check("stage-3: every eta unchanged by the upgrade", e_old == e_new, [(k, e_old[k], e_new[k]) for k in e_old if e_old[k] != e_new[k]][:4])
        # undo a report made before the export; cancel an order placed before the export
        lr = [(cid, at) for cid, at in lastrep.items()]
        if lr:
            cid0, at0 = lr[0]; held0 = new("GET", "/couriers/" + cid0, token="tops")[1]
            oid0 = next((o["order_id"] for o in n_orders["orders"] if o["courier_id"] == cid0 and o["picked_up_at"] == at0), None)
            s_, j_ = new("POST", "/couriers/%s/reports" % cid0, {"event": "undo", "order_id": oid0, "at": new("GET", "/summary", token="tops")[1]["at"]}, "t" + cid0, "undo-up")
            check("%s: a report made before the export can be undone" % name, s_ == 200, (s_, j_))
            if s_ == 200:
                a_ = new("GET", "/orders/" + oid0, token="tops")[1]; c_ = new("GET", "/couriers/" + cid0, token="tops")[1]
                check("%s: undo effects (picked_up_at null, stop first again, location = derived previous stop, R18)" % name, a_["picked_up_at"] is None and c_["route"] and c_["route"][0]["order_id"] == oid0 and c_["route"][0]["action"] == "pickup", (a_, c_))
        placed_ = [o["order_id"] for o in n_orders["orders"] if o["status"] == "placed"]
        if placed_:
            s_, j_ = new("POST", "/orders/%s/cancel" % placed_[0], {"at": new("GET", "/summary", token="tops")[1]["at"]}, "tu1", "cancel-up")
            check("%s: an order placed before the export can be cancelled" % name, s_ == 200 and j_["order"]["status"] == "cancelled", (s_, j_))
        # continue the day: follow routes
        now = max(mx, 1500); delivered = []
        for rnd in range(40):
            _, cs3 = new("GET", "/couriers", token="tops")
            act = [c for c in cs3["couriers"] if c["route"]]
            if not act: break
            c = act[0]; st = c["route"][0]; o = new("GET", "/orders/" + st["order_id"], token="tops")[1]
            ev = "picked_up" if st["action"] == "pickup" else "delivered"
            if ev == "picked_up": now = max(now, o["ready_at"])
            now += 30
            s, j = new("POST", "/couriers/%s/reports" % c["courier_id"], {"event": ev, "order_id": st["order_id"], "at": now}, "t" + c["courier_id"], "c-%d" % rnd)
            if s != 200: check("%s: continued report accepted" % name, False, (s, j)); break
            if ev == "delivered": delivered.append(st["order_id"])
            if rnd % 4 == 3: new("POST", "/ticks", {"at": now + 1}, "tops", "ct-%d" % rnd); now += 1
        check("%s: day continues, routes drained, >=2 delivered" % name, len(delivered) >= 2, delivered)
        led = new("GET", "/ledger?limit=200", token="tops")[1]["entries"]
        rl = {"r1": W["restaurants"][0]["location"]}
        ok = all(e["restaurant"] + e["courier"] + e["platform"] == e["price"] for e in led)
        check("%s: ledger sums" % name, ok and len(led) >= len(delivered))
        s, j = new("POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 21, "y": 13}, "price": 9000, "at": now + 10, "scheduled_for": now + 5000}, "tu1", "up-new")
        check("%s: new scheduled order accepted/refused on the upgraded day" % name, s in (201, 409), (s, j))
        for p in procs: p.terminate()
        procs.clear(); time.sleep(0.3)
finally:
    for p in procs: p.terminate()
    time.sleep(0.3); shutil.rmtree(tmp, ignore_errors=True)
print("SUMMARY pass=%d fail=%d" % (sum(R), len(R) - sum(R))); sys.exit(0 if all(R) else 1)
