from runner import test
from lib import *
from drv import Driver
from t2_cap import cap_world
from t3_b1 import w3
from t3_b2 import check_etas

# ---- stage-3 survivors: k04 (shift end second), k06 (R14 late-report boundary), k13 (R15 departure kept on append)
def shift_end_world(E):
    w = w3(caps=(1, 1), shifts=[None, {"start": 1000, "end": E}])
    w["couriers"][1]["location"] = {"x": 10, "y": 12}
    return w

def queued_o2(s, E):
    s.reset(shift_end_world(E))
    o1 = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 0).body["order"]
    o2 = s.order("u1", "r1", {"x": 11, "y": 14}, 20000, 10).body["order"]
    g1, g2 = s.get_order(o1["order_id"]), s.get_order(o2["order_id"])
    if g1["courier_id"] != "c1" or g2["status"] != "placed": raise Skip("policy did not leave the second order queued behind c1")
    return o2

@test("SHF.6-end-second-not-on-shift", "Shifts (k04): on shift means start <= at < end; at == end the courier is off shift: an overdue order is not given to it at at == end, but is one second earlier (end = promised_by + 1)")
def _(s):
    o2 = queued_o2(s, 10 ** 6)
    P = o2["promised_by"]
    o2 = queued_o2(s, P)
    r = s.tick(P); eq(r.status, 200)
    eq(r.body["dispatches"], [], "at == shift.end: c2 is off shift, no dispatch (guard acts at promised_by, but not for an off-shift courier)")
    eq(s.get_order(o2["order_id"])["status"], "placed")
    o2 = queued_o2(s, P + 1)
    r = s.tick(P); eq(r.status, 200)
    eq(r.body["dispatches"], [{"courier_id": "c2", "order_id": o2["order_id"]}], "one second before the end c2 is on shift: the overdue order goes to it (R2: acts at promised_by)")

def late_shift_world(E):
    return w3(caps=(1,), shifts=[{"start": 0, "end": E}])

def late_flow(s, E):
    s.reset(late_shift_world(E))
    o1 = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 0).body["order"]
    o2 = s.order("u1", "r1", {"x": 11, "y": 14}, 20000, 10).body["order"]
    if s.get_order(o1["order_id"])["status"] != "dispatched" or s.get_order(o2["order_id"])["status"] != "placed": raise Skip("scenario: o1 dispatched, o2 queued")
    s.tick(2000)
    g1 = s.get_order(o1["order_id"])
    eq(s.report("c1", "picked_up", o1["order_id"], g1["ready_at"]).status, 200)
    r = s.report("c1", "delivered", o1["order_id"], g1["ready_at"] + 100); eq(r.status, 200, repr(r))
    return o2, r

@test("SHF.7-late-report-dispatch-time-off-shift", "Late reports + Shifts (R14): a late report whose `at` is on shift but whose dispatch time T = highest accepted at is off shift dispatches nothing to that courier; with the shift covering T, the overdue order is dispatched at T")
def _(s):
    o2, r = late_flow(s, 1000)       # shift ends 1000; at = 700-800 on shift, T = 2000 off shift
    eq(r.body["dispatches"], [], "T = 2000 is after the shift end: no dispatch to c1")
    eq(s.get_order(o2["order_id"])["status"], "placed")
    o2, r = late_flow(s, 5000)
    eq(r.body["dispatches"], [{"courier_id": "c1", "order_id": o2["order_id"]}], "on shift at both at and T: the overdue order is dispatched in this response")
    eq(s.get_order(o2["order_id"])["dispatched_at"], 2000, "made at the highest accepted at")

@test("ETA.4-departure-kept-on-append", "Delivery estimates (k13, R15): a courier on its way keeps its departure when a later response appends an order (first stop kept): the first order's eta still counts from the original departure")
def _(s):
    w = w3(caps=(2,), cloc=(50, 50)); s.reset(w)
    r1 = s.order("u1", "r1", {"x": 30, "y": 18}, 40000, 100); eq(r1.status, 201, repr(r1))
    o1 = r1.body["order"]
    if o1["status"] != "dispatched": raise Skip("o1 not dispatched at placement")
    d = Driver(s)
    e1 = s.get_order(o1["order_id"])["eta"]
    eq(e1, 100 + 20 * 78 + 20 * 26, "hand-worked: leaves (50,50) at 100, 78 blocks to r1, 26 blocks to the drop-off")
    r2 = s.order("u2", "r1", {"x": 12, "y": 16}, 40000, 400)
    if r2.status != 201: raise Skip("policy refused the second order")
    rec = s.get_courier("c1")
    if r2.body["order"]["order_id"] not in rec["order_ids"]: raise Skip("second order not dispatched to c1")
    eq(rec["route"][0], {"order_id": o1["order_id"], "action": "pickup"}, "first stop kept")
    eq(s.get_order(o1["order_id"])["eta"], e1, "eta of the first order unchanged: departure not reset by the append at 400")
    check_etas(s, d, "after the append")
