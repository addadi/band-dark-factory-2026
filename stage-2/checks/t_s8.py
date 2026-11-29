from runner import test
from lib import *
from t_s9 import cycle

def two_idle_world():
    return {"restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600}],
            "couriers": [{"courier_id": "c1", "location": {"x": 10, "y": 12}, "token": "tc1"},
                         {"courier_id": "c2", "location": {"x": 10, "y": 12}, "token": "tc2"}],
            "customers": [{"customer_id": "u1", "token": "tu1"}], "ops_token": "tops"}

@test("S8.1-guard-at-promised-by", "§1.4/R2 a tick at at == promised_by dispatches an accepted undispatched order to an idle courier in that very response (guard acts at <=)", "implied")
def _(s):
    s.reset(two_idle_world())
    o1, _d = s.place("u1", "r1", {"x": 10, "y": 13}, 10000, 0)
    o2, _d = s.place("u1", "r1", {"x": 10, "y": 14}, 10000, 0)
    g1, g2 = s.get_order(o1["order_id"]), s.get_order(o2["order_id"])
    if g1["status"] == "placed" or g2["status"] != "placed":
        raise Skip("policy dispatched both orders at placement; the queued-behind-busy-courier state is not reached")
    idle = [c["courier_id"] for c in s.world["couriers"] if s.get_courier(c["courier_id"])["status"] == "idle"]
    eq(len(idle), 1, "one courier idle")
    pb = g2["promised_by"]
    r = s.tick(pb); eq(r.status, 200)
    eq(r.body["dispatches"], [{"courier_id": idle[0], "order_id": o2["order_id"]}], "tick at at == promised_by must dispatch o2 to the idle courier (R2)")
    g = s.get_order(o2["order_id"]); eq((g["status"], g["courier_id"], g["dispatched_at"]), ("dispatched", idle[0], pb))

@test("S9.11-ledger-has-more-boundary", "§9 /ledger has_more is false exactly when no entry follows: limit == number of entries, and limit=1 after the second-to-last entry")
def _(s):
    s.reset(wide_world(6)); ids = []
    for i in range(5):
        o = cycle(s, "u1", {"x": 20 + i, "y": 15}, 6000 + i, 2000 * i); ids.append(o["order_id"])
    full = s.ops("GET", "/ledger?limit=200").body["entries"]; eq(len(full), 5)
    eids = [e["order_id"] for e in full]
    r = s.ops("GET", "/ledger?limit=5").body; eq((len(r["entries"]), r["has_more"]), (5, False), "limit == entries")
    r = s.ops("GET", "/ledger?limit=4").body; eq((len(r["entries"]), r["has_more"]), (4, True), "limit == entries-1")
    r = s.ops("GET", "/ledger?limit=1&after=" + eids[-2]).body; eq((len(r["entries"]), r["has_more"]), (1, False), "last entry, nothing after")
    r = s.ops("GET", "/ledger?limit=1&after=" + eids[-3]).body; eq((len(r["entries"]), r["has_more"]), (1, True), "one more after it")
    r = s.ops("GET", "/ledger?limit=5&after=" + eids[0]).body; eq((len(r["entries"]), r["has_more"]), (4, False))
    # same boundary on /orders
    r = s.ops("GET", "/orders?limit=5").body; eq((len(r["orders"]), r["has_more"]), (5, False), "orders limit == count")
    r = s.ops("GET", "/orders?limit=1&after=" + ids[-2]).body; eq((len(r["orders"]), r["has_more"]), (1, False), "orders: last one")
    r = s.ops("GET", "/orders?limit=1&after=" + ids[-3]).body; eq((len(r["orders"]), r["has_more"]), (1, True), "orders: one more after")
