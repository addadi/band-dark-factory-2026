"""Unit tests for the §12 starting policy (app/policy_start.py) through core."""
import json
import unittest
from unittest import mock

from app import core, policy_select, policy_start
from app.core import Refusal


def world(couriers, prep=590):
    return {
        "restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": prep}],
        "couriers": [{"courier_id": cid, "location": {"x": x, "y": y}, "token": "t" + cid} for cid, x, y in couriers],
        "customers": [{"customer_id": "u1", "token": "tu1"}],
        "ops_token": "tops",
    }


class Base(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(policy_select, "get", return_value=policy_start)
        p.start()
        self.addCleanup(p.stop)

    def place(self, st, at, drop=(10, 12), price=1000):
        return core.place_order(st, "u1", {"restaurant_id": "r1", "dropoff": {"x": drop[0], "y": drop[1]},
                                           "price": price, "at": at})


class AdmitTest(Base):
    def test_tie_goes_to_lowest_courier_id_and_dispatches_now(self):
        st = core.reset(world([("c2", 10, 12), ("c1", 50, 12), ("c3", 10, 13)]))
        _, body = self.place(st, 0)
        # every courier delivers on time: rise = price everywhere, lowest courier_id wins
        self.assertEqual(body["dispatches"], [{"courier_id": "c1", "order_id": "o000001"}])
        self.assertEqual(body["order"]["status"], "dispatched")

    def test_three_quarters_threshold_exact(self):
        # courier 97 blocks away: arrives 1940 s after `at`; promised_by = at + 590 + 900 -> late 450
        for price, accept in ((1000, True), (1004, True), (1001, False), (1003, False)):
            with self.subTest(price=price):
                st = core.reset(world([("c1", 107, 12)]))
                if accept:
                    self.assertEqual(self.place(st, 0, price=price)[0], 201)
                else:
                    with self.assertRaises(Refusal) as e:
                        self.place(st, 0, price=price)
                    self.assertEqual(e.exception.code, "no_capacity")
                    self.assertEqual(st.orders, {})
                    self.assertEqual(st.policy.get("queues", {}), {})

    def test_late_449_vs_451(self):
        st = core.reset(world([("c1", 106, 12)]))  # late 430 -> accepted
        self.assertEqual(self.place(st, 0)[0], 201)
        st = core.reset(world([("c1", 108, 12)]))  # late 470 -> 1000*1330//1800 = 738 < 750
        with self.assertRaises(Refusal):
            self.place(st, 0)

    def test_queue_behind_busy_courier_and_impossible(self):
        st = core.reset(world([("c1", 10, 12)], prep=0))
        # o1: dropoff 40 blocks away -> courier busy until 800
        self.place(st, 0, drop=(50, 12), price=1000)
        self.assertEqual(st.couriers["c1"]["status"], "to_pickup")
        # o2 at t=0, dropoff at the restaurant: promised_by 900; dispatched at 800 (after o1),
        # travels back 800 -> delivered 1600, late 700 -> 1000*1100//1800 = 611 < 750 -> refused
        with self.assertRaises(Refusal):
            self.place(st, 0, drop=(10, 12))
        # o3 dropoff next to o1's dropoff: dispatched 800, back to r1 800 s, then 800 s -> 2400 vs pb 1700
        with self.assertRaises(Refusal):
            self.place(st, 0, drop=(50, 12))

    def test_insertion_position_and_plan(self):
        st = core.reset(world([("c1", 10, 12)], prep=600))
        self.place(st, 0, drop=(10, 12))                    # o1 dispatched to c1, free at 600
        self.place(st, 0, drop=(10, 13), price=2000)        # o2 queued: dispatched 600, pb 1520
        self.assertEqual(st.policy["queues"], {"c1": ["o000002"]})
        self.place(st, 1, drop=(10, 12), price=5000)        # o3 earns more placed first
        self.assertEqual(st.policy["queues"]["c1"][0], "o000003")
        # deliver o1 at 600: the head of the queue is dispatched in the same response
        core.report(st, "c1", {"event": "picked_up", "order_id": "o000001", "at": 600})
        _, body = core.report(st, "c1", {"event": "delivered", "order_id": "o000001", "at": 600})
        self.assertEqual(body["dispatches"], [{"courier_id": "c1", "order_id": "o000003"}])
        self.assertEqual(body["courier"]["order_id"], "o000003")
        core.tick(st, {"at": 660})
        self.assertEqual(st.policy["queues"], {"c1": ["o000002"]})

    def test_refusal_leaves_policy_unchanged(self):
        st = core.reset(world([("c1", 10, 12)], prep=600))
        self.place(st, 0, drop=(10, 12))
        self.place(st, 0, drop=(10, 13), price=2000)
        st.orders["o000002"]["status"] = "dispatched"  # stale queue entry the policy has not reconciled yet
        st._placed.discard("o000002")
        before = json.dumps(st.policy, sort_keys=True)
        order = {"order_id": "o000003", "restaurant_id": "r1", "dropoff": {"x": 10, "y": 12}, "price": 1000,
                 "status": "placed", "placed_at": 10, "ready_at": 10, "promised_by": 9}  # impossible everywhere
        self.assertFalse(policy_start.admit(st, order, 10))
        self.assertEqual(json.dumps(st.policy, sort_keys=True), before)

    def test_reconcile_drops_guard_dispatched(self):
        st = core.reset(world([("c1", 10, 12)], prep=600))
        self.place(st, 0, drop=(10, 12))
        self.place(st, 0, drop=(10, 13), price=2000)
        st.orders["o000002"]["status"] = "dispatched"
        st._placed.discard("o000002")
        policy_start.reconcile(st)
        self.assertEqual(st.policy["queues"], {})


class NextFreeTest(Base):
    def test_states(self):
        st = core.reset(world([("c1", 0, 12)], prep=600))
        self.place(st, 0, drop=(10, 22))   # 10 blocks travel to r1 (200 s), ready 600, leg 200
        c = st.couriers["c1"]
        self.assertEqual(policy_start.next_free(st, c, 0), (800, {"x": 10, "y": 22}))
        self.assertEqual(policy_start.next_free(st, c, 700)[0], 900)   # pickup not reported by 700
        core.report(st, "c1", {"event": "picked_up", "order_id": "o000001", "at": 650})
        self.assertEqual(policy_start.next_free(st, c, 650)[0], 850)
        self.assertEqual(policy_start.next_free(st, c, 900)[0], 900)


if __name__ == "__main__":
    unittest.main()
