"""Unit tests for stage-2 policy_start / policy_opt (Optimizer). Run:
cd /var/tmp/band-v7/result/stage-2 && python3.12 -m unittest discover -s ../factory/stage-2/optimizer -p 'test_*.py' -t ../factory/stage-2/optimizer
"""
import os, sys, unittest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../stage-2")))
from app import policy_start, policy_opt  # noqa: E402


class S:
    pass


def mk_state():
    st = S()
    st.policy = {}
    st.restaurants = {"r1": {"restaurant_id": "r1", "location": {"x": 0, "y": 0}, "prep_seconds": 600}}
    st.couriers = {"c1": {"courier_id": "c1", "location": {"x": 0, "y": 1}, "capacity": 2, "order_ids": [], "route": [],
                          "status": "idle", "order_id": None, "delivered_count": 0}}
    st.orders = {}
    return st


def mk_order(oid, at, x, price=8000):
    ready = at + 600
    return {"order_id": oid, "customer_id": "u", "restaurant_id": "r1", "dropoff": {"x": x, "y": 0}, "price": price,
            "status": "placed", "placed_at": at, "ready_at": ready, "promised_by": ready + 20 * x + 900,
            "courier_id": None, "dispatched_at": None, "picked_up_at": None, "delivered_at": None}


def apply(st, at, res):
    d, r = res
    for cid, oid in d:
        st.orders[oid].update(status="dispatched", courier_id=cid, dispatched_at=at)
        st.couriers[cid]["order_ids"].append(oid)
    for cid, route in r.items():
        st.couriers[cid]["route"] = route


class Tests(unittest.TestCase):
    def full_courier(self, pol):
        st = mk_state()
        for i, at in ((1, 0), (2, 1)):
            o = mk_order("o%06d" % i, at, 5 * i)
            self.assertTrue(pol.admit(st, o, at))
            st.orders[o["order_id"]] = o
            apply(st, at, pol.plan(st, at, None))
        self.assertEqual(st.couriers["c1"]["order_ids"], ["o000001", "o000002"])
        return st

    def test_start_plans_pickup_courier_has_no_room_for(self):
        st = self.full_courier(policy_start)
        o = mk_order("o000003", 2, 6)
        self.assertTrue(policy_start.admit(st, o, 2))
        plan = st.policy["plans"]["c1"]
        # pickup of o3 sits before a held dropoff: the courier holds 2 of 2 there, so it cannot be dispatched it then
        i3 = plan.index({"order_id": "o000003", "action": "pickup"})
        drops = [k for k, s in enumerate(plan) if s["action"] == "dropoff" and s["order_id"] != "o000003"]
        self.assertLess(i3, max(drops))

    def test_opt_plans_pickup_only_after_room_frees(self):
        st = self.full_courier(policy_opt)
        o = mk_order("o000003", 2, 6)
        self.assertTrue(policy_opt.admit(st, o, 2))
        plan = st.policy["plans"]["c1"]
        i3 = plan.index({"order_id": "o000003", "action": "pickup"})
        first_drop = min(k for k, s in enumerate(plan) if s["action"] == "dropoff")
        self.assertGreater(i3, first_drop)

    def test_refusal_leaves_policy_unchanged(self):
        for pol in (policy_start, policy_opt):
            st = mk_state()
            st.policy = {"plans": {}, "dep": {"c1": 5}}
            o = mk_order("o000001", 0, 399)  # far: 399 blocks after ready, still possible? make it impossible
            o["promised_by"] = 0
            self.assertFalse(pol.admit(st, o, 10))
            self.assertEqual(st.policy, {"plans": {}, "dep": {"c1": 5}})

    def test_v1_queues_adopted_then_dropped(self):
        for pol in (policy_start, policy_opt):
            st = mk_state()
            o = mk_order("o000001", 0, 5)
            st.orders["o000001"] = o
            st.policy = {"v1_queues": {"c1": ["o000001"]}}
            d, r = pol.plan(st, 0, None)
            self.assertEqual(d, [("c1", "o000001")])
            self.assertNotIn("v1_queues", st.policy)
            self.assertEqual(r["c1"], [{"order_id": "o000001", "action": "pickup"},
                                       {"order_id": "o000001", "action": "dropoff"}])


if __name__ == "__main__":
    unittest.main()
