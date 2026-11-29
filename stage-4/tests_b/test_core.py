"""Unit tests for stage-4 app/core.py (Builder B). Run: cd stage-2 && python3.12 -m unittest discover -s tests_b -t ."""
import json
import types
import unittest
from unittest import mock

from app import core, policy_select
from app.core import Refusal


def world(caps=(1, 1), prep=600):
    return {
        "restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": prep},
                        {"restaurant_id": "r2", "location": {"x": 100, "y": 100}, "prep_seconds": 300}],
        "couriers": [dict({"courier_id": f"c{i}", "location": {"x": 3 * i, "y": 40}, "token": f"tc{i}"},
                          **({"capacity": cap} if cap is not None else {}))
                     for i, cap in enumerate(caps, start=1)],
        "customers": [{"customer_id": "u1", "token": "tu1"}, {"customer_id": "u2", "token": "tu2"}],
        "ops_token": "tops",
    }


def S(oid, action):
    return {"order_id": oid, "action": action}


class Stub:
    """A policy that accepts everything and returns the pairs/routes the test sets (then clears them)."""
    def __init__(self):
        self.accept = True
        self.pairs = []
        self.routes = {}
        self.seen = []

    def module(self):
        def plan(st, at, reporter=None):
            self.seen.append(reporter)
            p, r = list(self.pairs), dict(self.routes)
            self.pairs, self.routes = [], {}
            return p, r
        return types.SimpleNamespace(admit=lambda st, o, at: self.accept, plan=plan)


class Base(unittest.TestCase):
    caps = (1, 1)

    def setUp(self):
        self.pol = Stub()
        p = mock.patch.object(policy_select, "get", side_effect=lambda: self.pol.module())
        p.start()
        self.addCleanup(p.stop)
        self.st = core.reset(world(self.caps))

    def place(self, at=100, rid="r1", drop=(30, 18), price=8400, cust="u1", pairs=None, routes=None):
        self.pol.pairs = pairs or []
        self.pol.routes = routes or {}
        return core.place_order(self.st, cust, {"restaurant_id": rid, "dropoff": {"x": drop[0], "y": drop[1]},
                                                "price": price, "at": at})

    def rep(self, cid, event, oid, at, pairs=None, routes=None):
        self.pol.pairs = pairs or []
        self.pol.routes = routes or {}
        return core.report(self.st, cid, {"event": event, "order_id": oid, "at": at})

    def tick(self, at, pairs=None, routes=None):
        self.pol.pairs = pairs or []
        self.pol.routes = routes or {}
        return core.tick(self.st, {"at": at})

    def snap(self):
        return json.dumps(self.st.to_doc(), sort_keys=True)


class ResetTest(Base):
    def test_courier_record_and_capacity(self):
        st = core.reset(world((None, 3)))
        self.assertEqual(core.get_courier(st, "c1"), {
            "courier_id": "c1", "status": "idle", "location": {"x": 3, "y": 40}, "order_id": None,
            "delivered_count": 0, "capacity": 1, "order_ids": [], "route": [], "shift": None,
            "offline": False})
        self.assertEqual(core.get_courier(st, "c2")["capacity"], 3)
        for bad in (0, 5, True, 2.0, "2"):
            with self.assertRaises(Refusal):
                core.reset(world((bad, 1)))

    def test_duplicates(self):
        w = world(); w["customers"][0]["token"] = "tc1"
        with self.assertRaises(Refusal):
            core.reset(w)

    def test_list_couriers_in_id_order(self):
        w = world((1, 1)); w["couriers"].reverse()
        st = core.reset(w)
        self.assertEqual([c["courier_id"] for c in core.list_couriers(st)["couriers"]], ["c1", "c2"])


class CapacityRoutesTest(Base):
    caps = (2, 1)

    def test_dispatch_appends_stops_and_capacity(self):
        _, b = self.place(at=0, pairs=[("c1", "o000001")])
        self.assertEqual(b["dispatches"], [{"courier_id": "c1", "order_id": "o000001"}])
        self.assertEqual(b["routes"], [{"courier_id": "c1", "stops": [S("o000001", "pickup"), S("o000001", "dropoff")]}])
        self.assertEqual(b["order"]["status"], "dispatched")
        # two more orders in one response to c1 (capacity 2, holds 1): only the first fits
        self.place(at=1)
        self.place(at=2)
        _, b = self.tick(3, pairs=[("c1", "o000002"), ("c1", "o000003"), ("c2", "o000002"), ("c2", "o000003")])
        self.assertEqual(b["dispatches"], [{"courier_id": "c1", "order_id": "o000002"},
                                           {"courier_id": "c2", "order_id": "o000003"}])
        c1 = self.st.couriers["c1"]
        self.assertEqual(c1["order_ids"], ["o000001", "o000002"])
        self.assertEqual(c1["route"], [S("o000001", "pickup"), S("o000001", "dropoff"),
                                       S("o000002", "pickup"), S("o000002", "dropoff")])
        self.assertEqual([r["courier_id"] for r in b["routes"]], ["c1", "c2"])

    def test_same_courier_twice_in_one_response(self):
        self.place(at=0); self.place(at=0)
        _, b = self.tick(1, pairs=[("c1", "o000001"), ("c1", "o000002"), ("c1", "o000001")])
        self.assertEqual(len(b["dispatches"]), 2)
        self.assertEqual(self.st.couriers["c1"]["order_ids"], ["o000001", "o000002"])

    def test_policy_route_applied_when_valid(self):
        self.place(at=0, pairs=[("c1", "o000001")])
        # c1 is on its way to o1's pickup: a new route must start there
        self.place(at=1)
        good = [S("o000001", "pickup"), S("o000002", "pickup"), S("o000002", "dropoff"), S("o000001", "dropoff")]
        bad_first = [S("o000002", "pickup"), S("o000001", "pickup"), S("o000002", "dropoff"), S("o000001", "dropoff")]
        self.tick(2, pairs=[("c1", "o000002")], routes={"c1": bad_first})
        self.assertEqual(self.st.couriers["c1"]["route"][0], S("o000001", "pickup"))
        self.assertEqual(self.st.couriers["c1"]["route"][2:], [S("o000002", "pickup"), S("o000002", "dropoff")])
        _, b = self.tick(3, routes={"c1": good})
        self.assertEqual(self.st.couriers["c1"]["route"], good)
        self.assertEqual(b["routes"], [{"courier_id": "c1", "stops": good}])

    def test_idle_courier_route_free_first_stop(self):
        self.place(at=0); self.place(at=0)
        r = [S("o000002", "pickup"), S("o000001", "pickup"), S("o000001", "dropoff"), S("o000002", "dropoff")]
        _, b = self.tick(1, pairs=[("c1", "o000001"), ("c1", "o000002")], routes={"c1": r})
        self.assertEqual(self.st.couriers["c1"]["route"], r)
        self.assertEqual(self.st.couriers["c1"]["order_id"], "o000002")

    def test_invalid_routes_rejected(self):
        self.place(at=0, pairs=[("c1", "o000001")])
        self.place(at=1, pairs=[("c1", "o000002")])
        cur = list(self.st.couriers["c1"]["route"])
        p1, d1, p2, d2 = S("o000001", "pickup"), S("o000001", "dropoff"), S("o000002", "pickup"), S("o000002", "dropoff")
        bads = [
            [p1, d1, p2],                    # missing stop
            [p1, d1, p2, d2, d2],            # duplicate
            [p1, d2, p2, d1],                # dropoff before pickup
            [p1, d1, p2, {"order_id": "o000002", "action": "dropoff", "x": 1}],  # extra field
            [p1, d1, p2, S("o000009", "dropoff")],  # not held
            "nope",
        ]
        for bad in bads:
            _, b = self.tick(2, routes={"c1": bad})
            self.assertEqual(self.st.couriers["c1"]["route"], cur)
            self.assertEqual(b["routes"], [])

    def test_unchanged_route_not_reported(self):
        self.place(at=0, pairs=[("c1", "o000001")])
        _, b = self.tick(1, routes={"c1": [S("o000001", "pickup"), S("o000001", "dropoff")]})
        self.assertEqual(b["routes"], [])

    def test_reporter_may_reorder_all(self):
        self.place(at=0, pairs=[("c1", "o000001")])
        self.place(at=0, pairs=[("c1", "o000002")])
        self.tick(1, routes={"c1": [S("o000001", "pickup"), S("o000002", "pickup"),
                                    S("o000001", "dropoff"), S("o000002", "dropoff")]})
        # reporter: after this pickup the route is [p2, d1, d2]; it may start elsewhere
        new = [S("o000001", "dropoff"), S("o000002", "pickup"), S("o000002", "dropoff")]
        _, b = self.rep("c1", "picked_up", "o000001", 600, routes={"c1": new})
        self.assertEqual(self.pol.seen[-1], "c1")
        self.assertEqual(b["courier"]["route"], new)
        self.assertEqual((b["courier"]["status"], b["courier"]["order_id"]), ("to_dropoff", "o000001"))
        self.assertEqual(b["routes"], [{"courier_id": "c1", "stops": new}])


class ReportTableTest(Base):
    """Stage-2 report refusals, every cell: wrong_order → wrong_state → not_ready."""
    caps = (2, 1)

    def setup_state(self, state):
        """c1 holds o1 and o2 (route p1 d1 p2 d2) or nothing; c2 holds o3 (or o1 when c1 is idle)."""
        self.st = core.reset(world(self.caps))
        if state == "idle":
            self.place(at=0, pairs=[("c2", "o000001")])
            self.place(at=0)
            self.place(at=0)
        else:
            self.place(at=0, pairs=[("c1", "o000001")])
            self.place(at=0, pairs=[("c1", "o000002")])
            self.place(at=0, pairs=[("c2", "o000003")])
        if state == "first_dropoff":
            self.rep("c1", "picked_up", "o000001", 600)

    def test_every_cell(self):
        for state in ("idle", "first_pickup", "first_dropoff"):
            for event in ("picked_up", "delivered"):
                for which in ("first", "held_not_first", "other_courier", "unknown"):
                    for at in (599, 600):
                        with self.subTest(state=state, event=event, which=which, at=at):
                            self.setup_state(state)
                            oid = {"first": "o000001", "held_not_first": "o000002",
                                   "other_courier": "o000003", "unknown": "o999999"}[which]
                            held = state != "idle" and which in ("first", "held_not_first")
                            first_action = "pickup" if state == "first_pickup" else "dropoff"
                            event_action = "pickup" if event == "picked_up" else "dropoff"
                            if not held:
                                exp = "wrong_order"
                            elif which != "first" or event_action != first_action:
                                exp = "wrong_state"
                            elif event == "picked_up" and at < 600:
                                exp = "not_ready"
                            else:
                                exp = None
                            t = at if state != "first_dropoff" else at + 600
                            before = self.snap()
                            if exp is None:
                                status, b = self.rep("c1", event, oid, t)
                                self.assertEqual(status, 200)
                                self.assertEqual(set(b), {"courier", "dispatches", "routes"})
                                self.assertNotIn(S(oid, event_action), b["courier"]["route"])
                            else:
                                with self.assertRaises(Refusal) as e:
                                    self.rep("c1", event, oid, t)
                                self.assertEqual((e.exception.status, e.exception.code), (409, exp))
                                self.assertEqual(self.snap(), before)


class PayTest(Base):
    caps = (3, 1)

    def test_shared_travel(self):
        st = self.st
        # c1 at (3,40); r1 at (10,12); o1 drop (30,18), o2 drop (10,52)
        self.place(at=0, drop=(30, 18), pairs=[("c1", "o000001")])
        self.place(at=0, drop=(10, 52), pairs=[("c1", "o000002")])
        self.tick(1, routes={"c1": [S("o000001", "pickup"), S("o000002", "pickup"),
                                    S("o000001", "dropoff"), S("o000002", "dropoff")]})
        self.rep("c1", "picked_up", "o000001", 600)      # leg (3,40)->(10,12): nobody on board
        self.assertEqual((st.pay["o000001"], st.pay["o000002"]), (0, 0))
        self.rep("c1", "picked_up", "o000002", 600)      # leg 0 blocks, o1 on board
        self.assertEqual(st.pay["o000001"], 0)
        self.rep("c1", "delivered", "o000001", 1000)     # (10,12)->(30,18) = 26 blocks, n=2 -> 130 each
        self.assertEqual((st.pay["o000001"], st.pay["o000002"]), (130, 130))
        self.assertEqual(st.couriers["c1"]["location"], {"x": 30, "y": 18})
        self.rep("c1", "delivered", "o000002", 2000)     # (30,18)->(10,52) = 54 blocks, n=1 -> 540
        self.assertEqual(st.pay["o000002"], 670)
        led = core.list_ledger(st)["entries"]
        self.assertEqual(led[0], {"order_id": "o000001", "courier_id": "c1", "restaurant_id": "r1", "price": 8400,
                                  "restaurant": 5880, "courier": 730, "platform": 1790,
                                  "second_restaurant_id": None, "second_restaurant": 0})
        self.assertEqual(led[1]["courier"], 600 + 670)
        self.assertEqual(sum(led[1][k] for k in ("restaurant", "courier", "platform")), 8400)

    def test_single_order_equals_stage1_split(self):
        self.place(at=0, drop=(30, 18), pairs=[("c1", "o000001")])
        self.rep("c1", "picked_up", "o000001", 600)
        self.rep("c1", "delivered", "o000001", 1200)
        e = core.list_ledger(self.st)["entries"][0]
        self.assertEqual((e["restaurant"], e["courier"], e["platform"]), (5880, 860, 1660))  # §9 example

    def test_floor_per_order_and_cap(self):
        self.place(at=0, drop=(11, 12), price=1000, pairs=[("c1", "o000001")])
        self.place(at=0, drop=(399, 399), price=1000, pairs=[("c1", "o000002")])
        self.place(at=0, drop=(11, 13), price=1000, pairs=[("c1", "o000003")])
        self.tick(1, routes={"c1": [S("o000001", "pickup"), S("o000002", "pickup"), S("o000003", "pickup"),
                                    S("o000001", "dropoff"), S("o000003", "dropoff"), S("o000002", "dropoff")]})
        for o in ("o000001", "o000002", "o000003"):
            self.rep("c1", "picked_up", o, 600)
        self.rep("c1", "delivered", "o000001", 700)      # 1 block, n=3: floor(10/3)=3 each
        self.assertEqual([self.st.pay[o] for o in ("o000001", "o000002", "o000003")], [3, 3, 3])
        self.rep("c1", "delivered", "o000003", 800)      # 1 block, n=2: 5 each
        self.assertEqual(self.st.pay["o000003"], 8)
        self.rep("c1", "delivered", "o000002", 30000)
        e = core.list_ledger(self.st)["entries"][2]
        self.assertEqual((e["restaurant"], e["courier"], e["platform"]), (700, 300, 0))  # capped at price − restaurant

    def test_split_function(self):
        self.assertEqual(core.split(8400, 260), (5880, 0, 860, 1660))
        self.assertEqual(core.split(1000, 10000), (700, 0, 300, 0))


class ValueTableTest(unittest.TestCase):
    def order(self, delivered_at=None, price=1000, pb=1000):
        return {"delivered_at": delivered_at, "price": price, "promised_by": pb}

    def test_every_row(self):
        v = core.value_at
        self.assertEqual(v(self.order(1000), 5000), 1000)
        self.assertEqual(v(self.order(1001), 5000), 1000 * 1799 // 1800)
        self.assertEqual(v(self.order(2800), 5000), 0)
        self.assertEqual(v(self.order(2801, price=1001), 5000), -500)
        self.assertIsNone(v(self.order(None, price=1001), 2800))
        self.assertEqual(v(self.order(None, price=1001), 2801), -500)
        self.assertIsNone(v(self.order(2000), 1999))           # delivered later than t: not yet


class GuardTest(Base):
    caps = (2, 1)

    def test_guard_only_couriers_holding_nothing(self):
        self.place(at=0, pairs=[("c1", "o000001")])      # c1 holds one (room for one more), c2 idle
        self.place(at=0, drop=(10, 13))
        pb = self.st.orders["o000002"]["promised_by"]
        _, b = self.tick(pb)
        self.assertEqual(b["dispatches"], [{"courier_id": "c2", "order_id": "o000002"}])
        self.assertEqual([r["courier_id"] for r in b["routes"]], ["c2"])

    def test_no_idle_courier(self):
        self.place(at=0, pairs=[("c1", "o000001")])
        self.place(at=0, pairs=[("c2", "o000002")])
        self.place(at=0)
        _, b = self.tick(99999)
        self.assertEqual(b["dispatches"], [])


class AsOfTest(Base):
    def test_order_and_summary_as_of(self):
        st = self.st
        self.place(at=0, pairs=[("c1", "o000001")])            # pb = 600 + 520 + 900 = 2020
        self.place(at=100)
        self.rep("c1", "picked_up", "o000001", 600)
        self.rep("c1", "delivered", "o000001", 2120)            # late 100; guard dispatches o2 at 2120
        self.tick(5000)
        o = core.get_order(st, "o000001", 599)
        self.assertEqual((o["status"], o["courier_id"], o["dispatched_at"], o["picked_up_at"], o["delivered_at"]),
                         ("dispatched", "c1", 0, None, None))
        o = core.get_order(st, "o000001", 600)
        self.assertEqual((o["status"], o["picked_up_at"]), ("picked_up", 600))
        self.assertEqual(core.get_order(st, "o000001", 2120)["status"], "delivered")
        self.assertIsNone(core.get_order(st, "o000002", 99))
        o2 = core.get_order(st, "o000002", 100)
        self.assertEqual((o2["status"], o2["courier_id"], o2["dispatched_at"]), ("placed", None, None))
        self.assertEqual(core.get_order(st, "o000002", 5000), dict(core.get_order(st, "o000002"), eta=None))
        s = core.summary(st, 2119)
        self.assertEqual(s, {"at": 2119, "accepted": 2, "delivered": 0, "cancelled": 0, "value": 0,
                             "restaurant_total": 0, "courier_total": 0, "platform_total": 0})
        s = core.summary(st, 2120)
        self.assertEqual((s["delivered"], s["value"], s["courier_total"]), (1, 8400 * 1700 // 1800, 860))
        self.assertEqual(core.summary(st, 0)["accepted"], 1)
        pb2 = st.orders["o000002"]["promised_by"]
        self.assertEqual(core.summary(st, pb2 + 1800)["value"], 8400 * 1700 // 1800)
        self.assertEqual(core.summary(st, pb2 + 1801)["value"], 8400 * 1700 // 1800 - 4200)
        self.assertEqual(core.summary(st, st.max_at), core.summary(st))

    def test_delivered_late_after_threshold_keeps_penalty(self):
        self.place(at=0, pairs=[("c1", "o000001")])
        self.rep("c1", "picked_up", "o000001", 600)
        self.rep("c1", "delivered", "o000001", 9000)
        self.assertEqual(core.summary(self.st, 3821)["value"], -4200)
        self.assertEqual(core.summary(self.st, 9000)["value"], -4200)
        self.assertEqual(core.summary(self.st, 3820)["value"], 0)


class ReplayTest(Base):
    caps = (2, 2)

    def test_snapshot_plus_deltas_equals_state(self):
        snap = json.loads(json.dumps(self.st.to_doc()))
        self.st.take_changes()
        deltas = []
        self.place(at=0, pairs=[("c1", "o000001")]); deltas.append(self.st.take_changes())
        self.place(at=5, pairs=[("c1", "o000002")]); deltas.append(self.st.take_changes())
        self.rep("c1", "picked_up", "o000001", 600); deltas.append(self.st.take_changes())
        self.rep("c1", "delivered", "o000001", 900); deltas.append(self.st.take_changes())
        self.tick(9000); deltas.append(self.st.take_changes())
        r = core.State.from_doc(snap)
        for d in deltas:
            r.apply_changes(json.loads(json.dumps(d)))
        self.assertEqual(json.dumps(r.to_doc()), json.dumps(self.st.to_doc()))
        for t in (0, 600, 900, 9000):
            self.assertEqual(core.summary(r, t), core.summary(self.st, t))
        self.assertEqual(core.list_couriers(r), core.list_couriers(self.st))


class PolicyDeltaTest(Base):
    def test_policy_changes_journal_as_diffs(self):
        st = self.st
        snap = json.loads(json.dumps(st.to_doc()))
        st.take_changes()
        deltas = []
        st.policy["plans"] = {"c1": [S("o1", "pickup")], "c2": []}
        st.policy["dep"] = {"c1": 5}
        deltas.append(st.take_changes())
        st.policy["plans"]["c1"].append(S("o1", "dropoff"))      # in-place change of one courier
        deltas.append(st.take_changes())
        self.assertEqual(deltas[-1]["policy_d"], {"set": {}, "del": [], "sub": {
            "plans": {"set": {"c1": [S("o1", "pickup"), S("o1", "dropoff")]}, "del": []}}})
        del st.policy["plans"]["c2"]
        st.policy["dep"] = 7                                      # dict -> scalar
        st.policy["x"] = [1]
        deltas.append(st.take_changes())
        del st.policy["x"]
        deltas.append(st.take_changes())
        self.assertEqual(st.take_changes()["policy_d"], {"set": {}, "del": [], "sub": {}})
        r = core.State.from_doc(snap)
        for d in deltas:
            r.apply_changes(json.loads(json.dumps(d)))
        self.assertEqual(r.policy, st.policy)
        self.assertEqual(r.policy, {"plans": {"c1": [S("o1", "pickup"), S("o1", "dropoff")]}, "dep": 7})
        # replay of a replayed state keeps diffing correctly
        r.policy["dep"] = 8
        self.assertEqual(r.take_changes()["policy_d"]["set"], {"dep": 8})


if __name__ == "__main__":
    unittest.main()
