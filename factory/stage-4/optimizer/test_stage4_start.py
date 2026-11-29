"""Stage-4 cases for policy_start (Optimizer). Run: cd stage-4 && python3.12 -m unittest discover -s ../factory/stage-4/optimizer -p 'test_*.py' -t ../factory/stage-4/optimizer"""
import os, sys, unittest
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../stage-4")))
from app import policy_start as P  # noqa: E402
from test_policy_start import state, order  # noqa: E402


def two_rest(st, oid, at, x):
    st.restaurants["r2"] = {"restaurant_id": "r2", "location": {"x": 0, "y": 20}, "prep_seconds": 600}
    o = order(oid, at, x)
    o.update(second_restaurant_id="r2", second_ready_at=at + 600, second_picked_up_at=None, cancelled_at=None)
    o["promised_by"] = o["ready_at"] + 20 * 20 + 20 * (20 + x) + 900
    return o


def courier(st, cid, loc, **kw):
    st.couriers[cid] = dict(st.couriers["c1"], courier_id=cid, location={"x": loc[0], "y": loc[1]}, order_ids=[],
                            route=[], **kw)


def apply(st, at, res):
    d, r = res
    for cid, oid in d:
        st.orders[oid].update(status="dispatched", courier_id=cid, dispatched_at=at)
        st.couriers[cid]["order_ids"].append(oid)
        o = st.orders[oid]
        st.couriers[cid]["route"] = st.couriers[cid]["route"] + [{"order_id": oid, "action": "pickup"}] + (
            [{"order_id": oid, "action": "second_pickup"}] if o.get("second_restaurant_id") else []) + [
            {"order_id": oid, "action": "dropoff"}]
    for cid, route in r.items():
        st.couriers[cid]["route"] = route


class Tests(unittest.TestCase):
    def test_two_restaurant_pickups_adjacent(self):
        st = state(loc=(0, 25))  # nearer r2 (0,20) than r1 (0,0)
        o = two_rest(st, "o000001", 0, 5)
        self.assertTrue(P.admit(st, o, 0))
        plan = st.policy["plans"]["c1"]
        acts = [s["action"] for s in plan]
        self.assertEqual(acts[-1], "dropoff")
        self.assertEqual(sorted(acts[:2]), ["pickup", "second_pickup"])
        st.orders["o000001"] = o
        d, r = P.plan(st, 0, None)
        self.assertEqual(d, [("c1", "o000001")])
        self.assertEqual(len(r["c1"]), 3)

    def test_two_restaurant_counts_once_on_board(self):
        st = state()
        st.couriers["c1"]["capacity"] = 1
        o = two_rest(st, "o000001", 0, 5)
        self.assertTrue(P.admit(st, o, 0))  # both pickups of one order: load 1, not 2

    def test_cancelled_order_leaves_plan(self):
        st = state()
        st.couriers["c1"]["shift"] = {"start": 0, "end": 10 ** 6}
        o = order("o000001", 0, 5, ready=9000)  # far: planned, not dispatched (window)
        self.assertTrue(P.admit(st, o, 0))
        st.orders["o000001"] = o
        o["status"], o["cancelled_at"] = "cancelled", 10
        st.last_events = [("cancel", "o000001")]
        d, r = P.plan(st, 10, None)
        self.assertEqual(d, [])
        self.assertEqual(st.policy["plans"], {})

    def test_offline_returns_orders_to_other_couriers(self):
        st = state()
        courier(st, "c2", (0, 12))
        o = order("o000001", 0, 5)
        self.assertTrue(P.admit(st, o, 0))
        st.orders["o000001"] = o
        apply(st, 0, P.plan(st, 0, None))
        self.assertEqual(st.couriers["c1"]["order_ids"], ["o000001"])
        # c1 goes offline before picking anything up: core sends the order back
        c1 = st.couriers["c1"]
        c1.update(offline=True, order_ids=[], route=[])
        o.update(status="placed", courier_id=None, dispatched_at=None)
        st.last_events = [("offline", "c1", ["o000001"])]
        d, r = P.plan(st, 60, "c1")
        self.assertEqual(d, [("c2", "o000001")])
        self.assertNotIn("c1", st.policy["plans"])

    def test_offline_courier_takes_no_new_order(self):
        st = state()
        st.couriers["c1"]["offline"] = True
        self.assertFalse(P.admit(st, order("o000001", 0, 5), 0))

    def test_undo_drops_returned_and_replans(self):
        st = state()
        o4, o7 = order("o000004", 0, 5), order("o000007", 0, 6)
        for o in (o4, o7):
            self.assertTrue(P.admit(st, o, 0))
            st.orders[o["order_id"]] = o
        apply(st, 0, P.plan(st, 0, None))
        c = st.couriers["c1"]
        self.assertEqual(sorted(c["order_ids"]), ["o000004", "o000007"])
        # undo of a pickup of o4: o7 dispatched since goes back to placed; route starts with o4's pickup again
        o7.update(status="placed", courier_id=None, dispatched_at=None)
        c["order_ids"] = ["o000004"]
        c["route"] = [{"order_id": "o000004", "action": "pickup"}, {"order_id": "o000004", "action": "dropoff"}]
        c["depart_at"], c["depart_from"] = 100, {"x": 0, "y": 10}
        st.last_events = [("undo", "c1", {"order_id": "o000004", "action": "pickup"}, ["o000007"])]
        d, r = P.plan(st, 100, "c1")
        self.assertIn(("c1", "o000007"), d)  # tried again in every plan, this one included
        self.assertEqual(r["c1"][0], {"order_id": "o000004", "action": "pickup"})

    def test_late_order_to_lowest_idle_courier(self):
        st = state()
        courier(st, "c0", (300, 300))
        courier(st, "c2", (0, 1))
        o = order("o000001", 0, 5)
        o["promised_by"] = 50
        st.orders["o000001"] = o  # placed, unplanned
        d, r = P.plan(st, 60, None)
        self.assertEqual(d, [("c0", "o000001")])  # lowest courier_id, not the nearest
        st2 = state()
        courier(st2, "c0", (300, 300), offline=True)
        st2.orders["o000001"] = dict(o)
        self.assertEqual(P.plan(st2, 60, None)[0], [("c1", "o000001")])


if __name__ == "__main__":
    unittest.main()
