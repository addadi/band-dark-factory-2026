"""Unit tests for stage-4 policy_start (stage-3 cases kept) (Optimizer). Run:
cd /var/tmp/band-v7/result/stage-3 && python3.12 -m unittest discover -s ../factory/stage-3/optimizer -p 'test_*.py' -t ../factory/stage-3/optimizer
"""
import os, sys, unittest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../stage-4")))
from app import policy_start as P  # noqa: E402


class S:
    pass


def state(shift=None, traffic=None, loc=(0, 10)):
    st = S()
    st.policy = {}
    st.traffic = traffic or [{"from": 0, "seconds_per_block": 20}]
    st.restaurants = {"r1": {"restaurant_id": "r1", "location": {"x": 0, "y": 0}, "prep_seconds": 600}}
    st.couriers = {"c1": {"courier_id": "c1", "location": {"x": loc[0], "y": loc[1]}, "capacity": 2, "order_ids": [],
                          "route": [], "status": "idle", "order_id": None, "delivered_count": 0, "shift": shift,
                          "last_report_at": None, "depart_at": None, "depart_from": None}}
    st.orders = {}
    return st


def order(oid, at, x, ready=None, price=8000, rate=20):
    ready = at + 600 if ready is None else ready
    return {"order_id": oid, "customer_id": "u", "restaurant_id": "r1", "dropoff": {"x": x, "y": 0}, "price": price,
            "status": "placed", "placed_at": at, "ready_at": ready, "promised_by": ready + rate * x + 900,
            "scheduled_for": None if ready == at + 600 else ready,
            "courier_id": None, "dispatched_at": None, "picked_up_at": None, "delivered_at": None}


class Tests(unittest.TestCase):
    def test_rate_is_last_entry_at_or_before_t(self):
        st = state(traffic=[{"from": 0, "seconds_per_block": 20}, {"from": 100, "seconds_per_block": 50}])
        a, b = {"x": 0, "y": 0}, {"x": 3, "y": 4}
        self.assertEqual(P._travel(st, a, b, 99), 140)
        self.assertEqual(P._travel(st, a, b, 100), 350)

    def test_traffic_makes_plan_impossible(self):
        # courier 10 blocks from the restaurant; at 120 s/block it reaches it at 1200 > promised_by (600+900+...)
        o = order("o000001", 0, 30)
        st = state(traffic=[{"from": 0, "seconds_per_block": 120}])
        o["promised_by"] = o["ready_at"] + 120 * 30 + 900
        self.assertTrue(P.admit(st, o, 0))  # 10*120=1200 to restaurant, ready 600 -> pickup 1200, +3600 -> 4800 <= 5100
        st2 = state(traffic=[{"from": 0, "seconds_per_block": 120}], loc=(0, 30))
        self.assertFalse(P.admit(st2, o, 0))  # 30*120=3600 to restaurant, +3600 -> 7200 > 5100+... late 2100 > 1800

    def test_shift_end_blocks_pickup(self):
        o = order("o000001", 0, 5)
        st = state(shift={"start": 0, "end": 1})
        self.assertTrue(P.admit(st, o, 0))  # leaves at 0 < end
        st = state(shift={"start": 0, "end": 100})
        self.assertFalse(P.admit(st, o, 100))  # leaves at 100 >= end

    def test_plan_starts_at_shift_start(self):
        # off-shift courier until 5000: a pickup it would leave for at 5000 > promised_by is impossible
        o = order("o000001", 0, 5)  # promised_by 600+100+900 = 1600
        st = state(shift={"start": 5000, "end": 9000})
        self.assertFalse(P.admit(st, o, 0))

    def test_window_passes_over_far_scheduled_order(self):
        st = state()
        far = order("o000001", 0, 5, ready=5000)
        near = order("o000002", 1, 6)
        for o, at in ((far, 0), (near, 1)):
            self.assertTrue(P.admit(st, o, at))
            st.orders[o["order_id"]] = o
        d, r = P.plan(st, 1, None)
        self.assertEqual(d, [("c1", "o000002")])  # o1 is more than 1,800 s from ready_at: passed over
        d, _ = P.plan(st, 3200, None)
        self.assertIn(("c1", "o000001"), d)

    def test_no_dispatch_off_shift(self):
        st = state(shift={"start": 0, "end": 50})
        o = order("o000001", 0, 5)
        self.assertTrue(P.admit(st, o, 0))
        st.orders["o000001"] = o
        self.assertEqual(P.plan(st, 50, None)[0], [])
        self.assertEqual(P.plan(st, 49, None)[0], [("c1", "o000001")])

    def test_stage2_policy_shape_accepted(self):
        st = state()
        o = order("o000001", 0, 5)
        st.orders["o000001"] = o
        st.policy = {"plans": {"c1": [{"order_id": "o000001", "action": "pickup"},
                                      {"order_id": "o000001", "action": "dropoff"}]}, "dep": {"c1": 0}}
        d, r = P.plan(st, 0, None)
        self.assertEqual(d, [("c1", "o000001")])
        self.assertNotIn("dep", st.policy)

    def test_depart_at_used_for_courier_on_its_way(self):
        st = state()
        o = order("o000001", 0, 5)
        o.update(status="dispatched", courier_id="c1", dispatched_at=0)
        st.orders["o000001"] = o
        c = st.couriers["c1"]
        c.update(order_ids=["o000001"], route=[{"order_id": "o000001", "action": "pickup"},
                                               {"order_id": "o000001", "action": "dropoff"}],
                 depart_at=700, depart_from={"x": 0, "y": 10})
        self.assertEqual(P.start_point(st, "c1", 800), (700, {"x": 0, "y": 10}))


if __name__ == "__main__":
    unittest.main()
