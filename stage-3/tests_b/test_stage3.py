"""Stage-3 unit tests (Builder B): traffic, shifts, scheduled orders, late reports, eta."""
import json
import unittest

from app import core
from app.core import Refusal
from tests_b.test_core import Base, S, world


def w3(**kw):
    w = world(kw.pop("caps", (1, 1)), kw.pop("prep", 600))
    for i, sh in enumerate(kw.pop("shifts", ()), start=0):
        if sh is not None:
            w["couriers"][i]["shift"] = {"start": sh[0], "end": sh[1]}
    if "traffic" in kw:
        w["traffic"] = kw.pop("traffic")
    return w


class TrafficTest(Base):
    def test_rate_and_travel(self):
        tr = [{"from": 0, "seconds_per_block": 20}, {"from": 100, "seconds_per_block": 32},
              {"from": 200, "seconds_per_block": 5}]
        self.assertEqual([core.rate_at(tr, t) for t in (0, 99, 100, 199, 200, 10**6)], [20, 20, 32, 32, 5, 5])
        a, b = {"x": 0, "y": 0}, {"x": 3, "y": 4}
        self.assertEqual(core.travel(a, b, 150, tr), 7 * 32)
        self.assertEqual(core.travel(a, b), 140)

    def test_promise_uses_rate_at_ready_at(self):
        self.st = core.reset(w3(traffic=[{"from": 0, "seconds_per_block": 20}, {"from": 700, "seconds_per_block": 40}]))
        _, b = self.place(at=50)                       # ready 650 -> rate 20; r1 (10,12) -> (30,18) = 26 blocks
        self.assertEqual(b["order"]["promised_by"], 650 + 26 * 20 + 900)
        _, b = self.place(at=150)                      # ready 750 -> rate 40
        self.assertEqual(b["order"]["promised_by"], 750 + 26 * 40 + 900)

    def test_invalid_traffic(self):
        bad = [[], [{"from": 5, "seconds_per_block": 20}],
               [{"from": 0, "seconds_per_block": 20}, {"from": 0, "seconds_per_block": 30}],
               [{"from": 0, "seconds_per_block": 4}], [{"from": 0, "seconds_per_block": 121}],
               [{"from": 0, "seconds_per_block": 20.0}], [{"from": 0, "seconds_per_block": True}],
               [{"from": 0, "seconds_per_block": 20, "x": 1}], "nope"]
        for tr in bad:
            with self.assertRaises(Refusal):
                core.reset(w3(traffic=tr))
        core.reset(w3(traffic=[{"from": 0, "seconds_per_block": 5}, {"from": 1, "seconds_per_block": 120}]))


class ShiftTest(Base):
    def test_record_and_validation(self):
        st = core.reset(w3(shifts=[(3600, 28800)]))
        self.assertEqual(core.get_courier(st, "c1")["shift"], {"start": 3600, "end": 28800})
        self.assertIsNone(core.get_courier(st, "c2")["shift"])
        self.assertNotIn("depart_at", core.get_courier(st, "c1"))
        for sh in ((5, 5), (-1, 3), (10, 2)):
            with self.assertRaises(Refusal):
                core.reset(w3(shifts=[sh]))

    def test_dispatch_only_on_shift(self):
        self.st = core.reset(w3(shifts=[(1000, 2000), None]))
        _, b = self.place(at=999, pairs=[("c1", "o000001")])     # before start
        self.assertEqual(b["dispatches"], [])
        _, b = self.tick(1000, pairs=[("c1", "o000001")])        # start <= at
        self.assertEqual(b["dispatches"], [{"courier_id": "c1", "order_id": "o000001"}])
        self.place(at=2000)
        _, b = self.tick(2000, pairs=[("c1", "o000002")])        # at == end: off shift (and full)
        self.assertEqual(b["dispatches"], [])

    def test_guard_counts_only_on_shift(self):
        self.st = core.reset(w3(shifts=[(0, 100), (5000, 6000)]))
        self.place(at=0, drop=(10, 13))
        pb = self.st.orders["o000001"]["promised_by"]
        _, b = self.tick(pb)                       # c1 ended at 100, c2 starts at 5000: nobody eligible
        self.assertEqual(b["dispatches"], [])
        _, b = self.tick(5000)
        self.assertEqual(b["dispatches"], [{"courier_id": "c2", "order_id": "o000001"}])

    def test_keeps_orders_after_shift_end(self):
        self.st = core.reset(w3(shifts=[(0, 700)]))
        self.place(at=0, pairs=[("c1", "o000001")])
        self.rep("c1", "picked_up", "o000001", 800)
        _, b = self.rep("c1", "delivered", "o000001", 900)
        self.assertEqual(b["courier"]["delivered_count"], 1)


class ScheduledTest(Base):
    def test_scheduled_ready_and_promise(self):
        _, b = core.place_order(self.st, "u1", {"restaurant_id": "r1", "dropoff": {"x": 30, "y": 18},
                                                "price": 5000, "at": 100, "scheduled_for": 5000})
        o = b["order"]
        self.assertEqual((o["scheduled_for"], o["ready_at"], o["promised_by"]), (5000, 5000, 5000 + 520 + 900))
        _, b = self.place(at=101)
        self.assertIsNone(b["order"]["scheduled_for"])
        with self.assertRaises(Refusal):
            core.place_order(self.st, "u1", {"restaurant_id": "r1", "dropoff": {"x": 30, "y": 18},
                                             "price": 5000, "at": 200, "scheduled_for": 799})
        core.place_order(self.st, "u1", {"restaurant_id": "r1", "dropoff": {"x": 30, "y": 18},
                                         "price": 5000, "at": 200, "scheduled_for": 800})


class LateReportTest(Base):
    caps = (2, 1)

    def test_report_stale_cells(self):
        st = self.st
        self.place(at=0, pairs=[("c1", "o000001")])
        self.tick(500)
        self.place(at=500, pairs=[("c1", "o000002")])        # dispatched_at 500
        R = lambda ev, oid, at: core.report_stale(st, "c1", {"event": ev, "order_id": oid, "at": at})
        self.assertFalse(R("picked_up", "o000001", 0))          # no previous report; dispatched_at 0
        self.assertTrue(R("picked_up", "o000002", 499))         # before its dispatched_at
        self.assertFalse(R("picked_up", "o000002", 500))
        self.assertFalse(R("delivered", "o000002", 10))         # delivered: only the previous-report bound
        self.assertFalse(R("picked_up", "o999999", 0))          # unknown: left to wrong_order
        self.rep("c1", "picked_up", "o000001", 600)
        self.assertTrue(R("delivered", "o000001", 599))         # lower than previous report
        self.assertFalse(R("delivered", "o000001", 600))        # R16: equal is accepted

    def test_late_report_effect_at_own_at_dispatch_at_T(self):
        st = self.st
        self.place(at=0, drop=(10, 12), pairs=[("c1", "o000001")])   # pb = 600 + 0 + 900 = 1500
        self.place(at=0, drop=(10, 12))
        self.tick(5000)        # guard dispatches o2 to c2 at 5000 (past promise); o1 undelivered past pb+1800
        self.assertEqual(core.summary(st)["value"], -4200 * 2)     # o1 and o2 both past pb + 1800
        self.rep("c1", "picked_up", "o000001", 600)
        self.place(at=5000)
        _, b = self.rep("c1", "delivered", "o000001", 1400, pairs=[("c1", "o000003")])
        o1 = st.orders["o000001"]
        self.assertEqual((o1["picked_up_at"], o1["delivered_at"]), (600, 1400))
        self.assertEqual(st.max_at, 5000)
        self.assertEqual(b["dispatches"], [{"courier_id": "c1", "order_id": "o000003"}])
        self.assertEqual(st.orders["o000003"]["dispatched_at"], 5000)
        self.assertEqual(core.summary(st)["value"], 8400 - 4200)    # o1's value follows delivered_at
        self.assertEqual(st.couriers["c1"]["depart_at"], 5000)
        self.assertEqual(st.couriers["c1"]["last_report_at"], 1400)

    def test_r14_late_report_across_shift_end(self):
        self.st = core.reset(w3(caps=(2, 1), shifts=[(0, 3000)]))
        self.place(at=0, drop=(10, 12), pairs=[("c1", "o000001")])
        self.rep("c1", "picked_up", "o000001", 600)
        self.tick(3500)
        self.place(at=3500)
        _, b = self.rep("c1", "delivered", "o000001", 700, pairs=[("c1", "o000002")])
        self.assertEqual(b["dispatches"], [])      # on shift at 700 but not at T = 3500

    def test_as_of_with_late_ledger(self):
        st = self.st
        self.place(at=0, drop=(10, 12), pairs=[("c1", "o000001")])
        self.place(at=0, drop=(10, 12), pairs=[("c2", "o000002")])
        self.rep("c2", "picked_up", "o000002", 600)
        self.rep("c2", "delivered", "o000002", 900)
        self.rep("c1", "picked_up", "o000001", 600)
        self.rep("c1", "delivered", "o000001", 700)              # late: ledger order o2, o1
        self.assertEqual([e["order_id"] for e in core.list_ledger(st)["entries"]], ["o000002", "o000001"])
        self.assertEqual(core.summary(st, 800)["delivered"], 1)
        self.assertEqual(core.summary(st, 899)["delivered"], 1)
        self.assertEqual(core.summary(st, 900)["delivered"], 2)


class EtaTest(Base):
    caps = (2, 1)

    def test_eta_route_walk(self):
        st = core.reset(w3(caps=(2, 1), traffic=[{"from": 0, "seconds_per_block": 20},
                                                 {"from": 1000, "seconds_per_block": 10}]))
        self.st = st
        # c1 at (3,40); r1 (10,12) 35 blocks; o1 drop (30,18) 26 blocks
        _, b = self.place(at=0, pairs=[("c1", "o000001")])
        # leave 0 at rate 20: arrive 700, ready 600 -> made 700; leave 700 rate 20: +520 -> 1220
        self.assertEqual(b["order"]["eta"], 1220)
        self.assertEqual(core.get_order(st, "o000001")["eta"], 1220)
        self.place(at=10, drop=(10, 13))                        # o2, ready 610
        self.tick(20, pairs=[("c1", "o000002")])                # route p1 d1 p2 d2; depart unchanged
        # p2 after d1 at 1220: leave 1220 rate 10: (30,18)->(10,12) 26 blocks -> 1480; d2 +1 block -> 1490
        self.assertEqual(core.get_order(st, "o000002")["eta"], 1490)
        self.assertEqual(st.couriers["c1"]["depart_at"], 0)
        # unreported stops no earlier than max_at
        self.tick(1300)
        self.assertEqual(core.get_order(st, "o000001")["eta"], 1300 + 26 * 10)  # p1 made at 1300, rate 10 then
        self.assertIsNone(core.get_order(st, "o000001", 100)["eta"])
        self.place(at=1300)
        self.assertIsNone(core.get_order(st, "o000003")["eta"])  # placed
        lst = {o["order_id"]: o["eta"] for o in core.list_orders(st)["orders"]}
        self.assertEqual(lst["o000001"], 1560)

    def test_depart_after_own_report(self):
        st = self.st
        self.place(at=0, drop=(30, 18), pairs=[("c1", "o000001")])
        self.rep("c1", "picked_up", "o000001", 700)
        c = st.couriers["c1"]
        self.assertEqual((c["depart_at"], c["depart_from"]), (700, {"x": 10, "y": 12}))
        self.assertEqual(core.get_order(st, "o000001")["eta"], 700 + 520)
        self.rep("c1", "delivered", "o000001", 1220)
        self.assertIsNone(st.couriers["c1"]["depart_at"])
        self.assertEqual(st.orders["o000001"]["status"], "delivered")
        self.assertIsNone(core.get_order(st, "o000001")["eta"])


class ReplayTest3(Base):
    def test_hidden_fields_survive_snapshot_and_deltas(self):
        st = core.reset(w3(shifts=[(0, 9000)], traffic=[{"from": 0, "seconds_per_block": 30}]))
        self.st = st
        snap = json.loads(json.dumps(st.to_doc()))
        st.take_changes()
        ds = []
        self.place(at=0, pairs=[("c1", "o000001")]); ds.append(st.take_changes())
        self.rep("c1", "picked_up", "o000001", 700); ds.append(st.take_changes())
        core.place_order(st, "u1", {"restaurant_id": "r1", "dropoff": {"x": 1, "y": 1}, "price": 2000, "at": 800,
                                    "scheduled_for": 9000}); ds.append(st.take_changes())
        r = core.State.from_doc(snap)
        for d in ds:
            r.apply_changes(json.loads(json.dumps(d)))
        self.assertEqual(json.dumps(r.to_doc(), sort_keys=True), json.dumps(st.to_doc(), sort_keys=True))
        self.assertEqual(core.list_orders(r), core.list_orders(st))


if __name__ == "__main__":
    unittest.main()
