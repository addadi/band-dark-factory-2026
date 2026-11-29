from runner import test
from lib import *
from drv import Driver
from t3_b1 import w3
from t4_b1 import tworest, two
from t4_b2 import picked

def replay(events, oid, T):
    st = {"placed": False, "c": None, "d": None, "p": None, "sp": None, "dl": None, "canc": None}
    for (o, at, kind, cid) in events:
        if o != oid or at > T: continue
        if kind == "placed": st["placed"] = True
        elif kind == "dispatched": st["c"], st["d"] = cid, at
        elif kind == "returned": st["c"], st["d"] = None, None
        elif kind == "picked_up": st["p"] = at
        elif kind == "second_picked_up": st["sp"] = at
        elif kind == "delivered": st["dl"] = at
        elif kind == "cancelled": st["canc"] = at
    return st

def view(events, f, T):
    st = replay(events, f["order_id"], T)
    if not st["placed"]: return None
    v = dict(f); v["eta"] = None
    v["courier_id"], v["dispatched_at"], v["picked_up_at"], v["second_picked_up_at"], v["delivered_at"], v["cancelled_at"] = st["c"], st["d"], st["p"], st["sp"], st["dl"], st["canc"]
    two_r = f["second_restaurant_id"] is not None
    if st["canc"] is not None: v["status"] = "cancelled"
    elif st["dl"] is not None: v["status"] = "delivered"
    elif st["p"] is not None and (not two_r or st["sp"] is not None): v["status"] = "picked_up"
    elif st["c"] is not None: v["status"] = "dispatched"
    else: v["status"] = "placed"
    return v

def summary_view(events, finals, ledger, T):
    placed = canc = dl = val = 0; led = {e["order_id"]: e for e in ledger}; tr = tc = tp = 0
    for f in finals:
        st = replay(events, f["order_id"], T)
        if not st["placed"]: continue
        placed += 1
        if st["canc"] is not None: canc += 1; continue
        if st["dl"] is not None:
            dl += 1; val += order_value(dict(f, delivered_at=st["dl"]))
            e = led.get(f["order_id"])
            if e: tr += e["restaurant"] + e["second_restaurant"]; tc += e["courier"]; tp += e["platform"]
        elif T > f["promised_by"] + 1800: val -= f["price"] // 2
    return {"at": T, "accepted": placed, "delivered": dl, "cancelled": canc, "value": val, "restaurant_total": tr, "courier_total": tc, "platform_total": tp}

def times(events, finals, mx):
    ts = {0, mx}
    for (o, at, k, c) in events: ts.update((at - 1, at, at + 1))
    for f in finals: ts.update((f["promised_by"] + 1799, f["promised_by"] + 1800, f["promised_by"] + 1801))
    return sorted(t for t in ts if 0 <= t <= mx)

def check_history(s, label=""):
    finals = s.all_orders(); ledger = s.all_ledger(); ev = list(s.mon.events); mx = s.summary()["at"]; bad = []
    check(s.mon.live, "model not live")
    for T in times(ev, finals, mx):
        sm = s.ops("GET", "/summary?as_of=%d" % T).body; e = summary_view(ev, finals, ledger, T)
        if sm != e: bad.append("%s summary as_of=%d: %r vs %r" % (label, T, sm, e))
        for f in finals:
            r = s.ops("GET", "/orders/%s?as_of=%d" % (f["order_id"], T)); v = view(ev, f, T)
            if v is None:
                if r.status != 404: bad.append("%s order %s as_of=%d should be 404: %r" % (label, f["order_id"], T, r))
            elif r.status != 200 or r.body != v: bad.append("%s order %s as_of=%d: expected %r got %r" % (label, f["order_id"], T, v, r.body))
        if len(bad) > 4: break
    check(not bad, "\n       ".join(bad[:5]))
    return ev, finals

def day_d1(s):
    s.reset(w3(caps=(2,)))
    a1 = s.order("u1", "r1", {"x": 10, "y": 14}, 40000, 0).body["order"]; a2 = s.order("u1", "r1", {"x": 11, "y": 14}, 40000, 1).body["order"]
    rec = s.get_courier("c1"); check(len(rec["order_ids"]) == 2, "scenario: both orders on c1")
    d = Driver(s); check(d.step(), "first stop report")
    kept = d.reports[-1][2]; gone = a2["order_id"] if kept == a1["order_id"] else a1["order_id"]
    at_off = s.hi + 50
    eq(s.offline("c1", at_off).status, 200)
    g = s.get_order(gone)
    if g["status"] != "placed": raise Skip("the returned order was redispatched (only one courier: cannot)")
    eq(s.cancel("u1", gone, s.hi + 10).status, 200)
    while d.step(): pass
    s.tick(s.hi + 4000)
    return kept, gone, at_off

@test("HIS.1-offline-return-and-cancel", "Reading the past across offline and cancel (R19): an order sent back to placed reads as dispatched between its dispatch and the return; cancelled_at is null before the cancel; the summary counts cancelled as of the time (orders and summary at every event time against the replay oracle)")
def _(s):
    kept, gone, at_off = day_d1(s)
    ev, finals = check_history(s, "d1")
    g1 = s.ops("GET", "/orders/%s?as_of=%d" % (gone, at_off - 1)).body
    eq((g1["status"], g1["courier_id"]), ("dispatched", "c1"), "before the offline report: dispatched")
    g2 = s.ops("GET", "/orders/%s?as_of=%d" % (gone, at_off)).body
    eq((g2["status"], g2["courier_id"], g2["dispatched_at"]), ("placed", None, None), "at the offline report's at: back to placed")

def day_d2(s):
    s.reset(w3(caps=(1,)))
    a = s.order("u1", "r1", {"x": 10, "y": 14}, 40000, 0).body["order"]
    d = Driver(s)
    d.step(); d.step()
    check(s.get_order(a["order_id"])["status"] == "delivered", "scenario: delivered")
    deliv = d.reports[-1]
    d.undo_last("c1", s.hi + 30)
    d.run()
    return a["order_id"], deliv

@test("HIS.2-undo-never-made", "Reading the past + undo: the stop taken back was never made (as_of between the original report and the undo shows no delivered_at), everything else the undo changes at its own at; the re-delivery shows from its own at")
def _(s):
    oid, deliv = day_d2(s)
    ev, finals = check_history(s, "d2")
    T = deliv[3] + 5
    g = s.ops("GET", "/orders/%s?as_of=%d" % (oid, T)).body
    eq((g["status"], g["delivered_at"]), ("picked_up", None), "the undone delivery never happened")
    sm = s.ops("GET", "/summary?as_of=%d" % T).body; eq(sm["delivered"], 0)

@test("HIS.3-rich-day", "Reading the past: a day mixing two-restaurant orders, offline, cancel, undo and late reports reads the same at every event time as the replay oracle")
def _(s):
    w = w3(caps=(2, 2, 1)); w["restaurants"] = tworest()["restaurants"]; s.reset(w)
    for i in range(8):
        r = (two(s, cust="u1" if i % 2 else "u2", drop=(20 + i, 24), price=50000 + i, at=7 * i) if i % 2 == 0 else
             s.order("u1" if i % 2 else "u2", "r1", {"x": 12 + i, "y": 16}, 40000 + i, 7 * i))
        check(r.status in (201, 409), repr(r))
    d = Driver(s)
    for _i in range(4): d.step()
    cs = s.ops("GET", "/couriers").body["couriers"]
    holder = [c for c in cs if c["order_ids"]]
    check(holder, "scenario: couriers hold orders")
    # undo the last report of the courier that just reported
    cid = d.reports[-1][0]
    if cid in d.last_leg: d.undo_last(cid, s.hi + 12)
    # offline a courier right after a report
    d.step(); cid2 = d.reports[-1][0]
    s.offline(cid2, s.hi + 3)
    placed = [o for o in s.all_orders() if o["status"] == "placed"]
    if placed: s.cancel(placed[0]["customer_id"], placed[0]["order_id"], s.hi + 4)
    while d.step(): pass
    s.tick(s.hi + 3000)
    check_history(s, "rich")
