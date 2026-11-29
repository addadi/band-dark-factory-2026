"""Unit tests for stage-3 policy_opt against policy_start (Optimizer). Run as test_policy_start.py."""
import os, sys, unittest
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../stage-3")))
from app import policy_start, policy_opt  # noqa: E402
from test_policy_start import state, order  # noqa: E402


class Tests(unittest.TestCase):
    def test_window_with_shift_end(self):
        # scheduled order ready at 5000 cannot be dispatched before 3200; the courier's shift ends at 1000
        for pol, ok in ((policy_start, True), (policy_opt, False)):
            st = state(shift={"start": 0, "end": 1000})
            self.assertEqual(pol.admit(st, order("o000001", 0, 5, ready=5000), 0), ok, pol.__name__)

    def test_window_delays_departure_only(self):
        st = state()
        self.assertTrue(policy_opt.admit(st, order("o000001", 0, 5, ready=5000), 0))  # all-day courier: fine

    def test_held_orders_take_room(self):
        for pol, before_drop in ((policy_start, True), (policy_opt, False)):
            st = state()
            for i, at in ((1, 0), (2, 1)):
                o = order("o%06d" % i, at, 5 * i)
                self.assertTrue(pol.admit(st, o, at))
                st.orders[o["order_id"]] = o
                d, r = pol.plan(st, at, None)
                for cid, oid in d:
                    st.orders[oid].update(status="dispatched", courier_id=cid, dispatched_at=at)
                    st.couriers[cid]["order_ids"].append(oid)
                for cid, route in r.items():
                    st.couriers[cid]["route"] = route
                    st.couriers[cid]["depart_at"], st.couriers[cid]["depart_from"] = at, {"x": 0, "y": 10}
            self.assertTrue(pol.admit(st, order("o000003", 2, 6), 2))
            plan = st.policy["plans"]["c1"]
            i3 = plan.index({"order_id": "o000003", "action": "pickup"})
            first_drop = min(k for k, s in enumerate(plan) if s["action"] == "dropoff")
            self.assertEqual(i3 < first_drop, before_drop, pol.__name__)


if __name__ == "__main__":
    unittest.main()
