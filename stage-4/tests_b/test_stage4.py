"""Stage-4 unit tests (Builder B): two-restaurant orders, cancellations, offline, undo, history."""
import json
import unittest

from app import core
from app.core import Refusal
from tests_b.test_core import Base, S, world


def w4(caps=(2, 1), **kw):
    w = world(caps, kw.pop("prep", 600))
    w["restaurants"].append({"restaurant_id": "r3", "location": {"x": 20, "y": 12}, "prep_seconds": 900})
    return w


class B4(Base):
    caps = (2, 1)

    def setUp(self):
        super().setUp()
        self.st = core.reset(w4(self.caps))

    def place2(self, at=0, r2="r3", drop=(30, 18), price=8400, pairs=None, routes=None, **extra):
        self.pol.pairs = pairs or []
        self.pol.routes = routes or {}
        body = {"restaurant_id": "r1", "dropoff": {"x": drop[0], "y": drop[1]}, "price": price, "at": at,
                "second_restaurant_id": r2}
        body.update(extra)
        return core.place_order(self.st, "u1", body)

    def cancel(self, oid, at, cust="u1", pairs=None):
        self.pol.pairs = pairs or []
        self.pol.routes = {}
        return core.cancel(self.st, cust, oid, {"at": at})

    def snap(self):
        return json.dumps(self.st.to_doc(), sort_keys=True)


class TwoRestaurantTest(B4):
    def test_fields_and_promise(self):
        _, b = self.place2(at=100)
        o = b["order"]
        # ready_at 700 (r1), second_ready_at 1000 (r3); ready = 1000; r1(10,12)->r3(20,12) 10 blocks; r3->(30,18) 16
        self.assertEqual((o["ready_at"], o["second_ready_at"], o["second_restaurant_id"], o["second_picked_up_at"]),
                         (700, 1000, "r3", None))
        self.assertEqual(o["promised_by"], 1000 + 10 * 20 + 16 * 20 + 900)
        self.assertIsNone(o["cancelled_at"])
        _, b = self.place2(at=100, scheduled_for=5000)
        self.assertEqual((b["order"]["ready_at"], b["order"]["second_ready_at"]), (5000, 5000))
        _, b = self.place(at=101)
        self.assertEqual((b["order"]["second_restaurant_id"], b["order"]["second_ready_at"]), (None, None))
        for bad in ("r1", "nope", 5):
            with self.assertRaises(Refusal):
                self.place2(at=102, r2=bad)

    def test_stops_reports_status_money(self):
        st = self.st
        _, b = self.place2(at=0, pairs=[("c2", "o000001")])
        self.assertEqual(b["routes"][0]["stops"], [S("o000001", "pickup"), S("o000001", "second_pickup"),
                                                  S("o000001", "dropoff")])
        # c2 is on its way: a route starting with the second pickup is refused (keeps its next stop)
        self.tick(1, routes={"c2": [S("o000001", "second_pickup"), S("o000001", "pickup"), S("o000001", "dropoff")]})
        self.assertEqual(st.couriers["c2"]["route"][0], S("o000001", "pickup"))
        # pickups in either order: an idle courier given the route in its dispatch response (o2: ready 602, second 902)
        self.place2(at=2, pairs=[("c1", "o000002")],
                    routes={"c1": [S("o000002", "second_pickup"), S("o000002", "pickup"), S("o000002", "dropoff")]})
        o = st.orders["o000002"]
        self.assertEqual(st.couriers["c1"]["status"], "to_pickup")
        with self.assertRaises(Refusal) as e:
            self.rep("c1", "picked_up", "o000002", 902)        # not the first stop
        self.assertEqual(e.exception.code, "wrong_state")
        with self.assertRaises(Refusal) as e:
            self.rep("c1", "second_picked_up", "o000002", 901)  # second_ready_at 902
        self.assertEqual(e.exception.code, "not_ready")
        self.rep("c1", "second_picked_up", "o000002", 902)
        self.assertEqual((o["status"], o["second_picked_up_at"]), ("dispatched", 902))
        self.assertEqual(st.couriers["c1"]["location"], {"x": 20, "y": 12})
        self.rep("c1", "picked_up", "o000002", 1100)            # leg r3 -> r1 10 blocks, on board (n=1): pay 100
        self.assertEqual((o["status"], st.pay["o000002"]), ("picked_up", 100))
        self.rep("c1", "delivered", "o000002", 1500)            # r1 -> (30,18) 26 blocks: pay 360
        e = core.list_ledger(st)["entries"][0]
        # restaurants 5880, second 2940, restaurant 2940, courier min(960, 2520)
        self.assertEqual((e["restaurant"], e["second_restaurant"], e["courier"], e["platform"], e["second_restaurant_id"]),
                         (2940, 2940, 960, 8400 - 5880 - 960, "r3"))
        self.assertEqual(core.summary(st)["restaurant_total"], 5880)

    def test_eta_waits_second_ready(self):
        st = self.st
        self.place2(at=0, pairs=[("c1", "o000001")])
        # c1 (3,40) -> r1 35 blocks 700 (ready 600) -> r3 10 blocks 900 (ready 900) -> drop 16 blocks 1220
        self.assertEqual(core.get_order(st, "o000001")["eta"], 1220)

    def test_one_pickup_counts_as_picked(self):
        self.place2(at=0, pairs=[("c1", "o000001")])
        self.rep("c1", "picked_up", "o000001", 700)
        with self.assertRaises(Refusal) as e:
            self.cancel("o000001", 800)
        self.assertEqual(e.exception.code, "too_late")
        self.rep_offline("c1", 800)
        self.assertEqual(self.st.couriers["c1"]["order_ids"], ["o000001"])

    def rep_offline(self, cid, at):
        self.pol.pairs, self.pol.routes = [], {}
        return core.report(self.st, cid, {"event": "offline", "at": at})


class CancelTest(B4):
    def test_cancel_table(self):
        st = self.st
        self.place(at=0)                                       # o1 placed
        self.place(at=0, pairs=[("c1", "o000002")])            # o2 dispatched
        _, b = self.cancel("o000001", 10)
        self.assertEqual((b["order"]["status"], b["order"]["cancelled_at"]), ("cancelled", 10))
        self.assertEqual(set(b), {"order", "dispatches", "routes"})
        for oid in ("o000001", "o000002"):                     # cancelled again / dispatched
            before = self.snap()
            with self.assertRaises(Refusal) as e:
                self.cancel(oid, 20)
            self.assertEqual((e.exception.status, e.exception.code), (409, "too_late"))
            self.assertEqual(self.snap(), before)
        self.rep("c1", "picked_up", "o000002", 600)
        self.rep("c1", "delivered", "o000002", 700)
        with self.assertRaises(Refusal):
            self.cancel("o000002", 800)
        self.assertEqual(core.summary(st)["cancelled"], 1)
        self.assertEqual(core.summary(st)["accepted"], 2)
        self.assertEqual([o["order_id"] for o in core.list_orders(st, "cancelled")["orders"]], ["o000001"])

    def test_cancelled_value_zero_and_never_dispatched(self):
        st = self.st
        self.place(at=0)
        pb = st.orders["o000001"]["promised_by"]
        self.st.couriers["c1"]["offline"] = True               # nobody eligible so it stays placed
        self.st.couriers["c2"]["offline"] = True
        self.tick(pb + 1801)
        self.assertEqual(core.summary(st)["value"], -4200)     # counted as lost
        _, b = self.cancel("o000001", pb + 1802, pairs=[("c1", "o000001")])
        self.assertEqual(core.summary(st)["value"], 0)         # value 0 even after lost
        self.assertEqual(b["dispatches"], [])
        st.couriers["c1"]["offline"] = False
        _, b = self.tick(pb + 1900, pairs=[("c1", "o000001")])
        self.assertEqual(b["dispatches"], [])


class OfflineTest(B4):
    caps = (3, 1)

    def test_offline_returns_unpicked(self):
        st = self.st
        self.place(at=0, pairs=[("c1", "o000001")])
        self.place(at=0, pairs=[("c1", "o000002")])
        self.place(at=0, drop=(11, 12))
        self.rep("c1", "picked_up", "o000001", 600)
        self.pol.pairs = [("c1", "o000003")]
        _, b = core.report(st, "c1", {"event": "offline", "at": 700})
        o2 = st.orders["o000002"]
        self.assertEqual((o2["status"], o2["courier_id"], o2["dispatched_at"]), ("placed", None, None))
        self.assertEqual(b["courier"]["order_ids"], ["o000001"])
        self.assertEqual(b["courier"]["route"], [S("o000001", "dropoff")])
        self.assertTrue(b["courier"]["offline"])
        self.assertEqual([d for d in b["dispatches"] if d["courier_id"] == "c1"], [])
        self.assertEqual(st.last_events, [("offline", "c1", ["o000002"])])
        self.assertEqual(st.history["o000002"][-1], [700, "returned", "c1"])
        with self.assertRaises(Refusal) as e:
            core.report(st, "c1", {"event": "offline", "at": 800})
        self.assertEqual(e.exception.code, "wrong_state")
        # finishes its route
        self.rep("c1", "delivered", "o000001", 900)
        # never dispatched again, guard ignores it
        self.place(at=900)
        pb = st.orders["o000004"]["promised_by"]
        _, b = self.tick(pb, pairs=[("c1", "o000004")])
        self.assertNotIn("c1", [d["courier_id"] for d in b["dispatches"]])

    def test_stale_rules(self):
        st = self.st
        self.place(at=0, pairs=[("c1", "o000001")])
        self.tick(500)
        R = lambda body: core.report_stale(st, "c1", body)
        self.assertTrue(R({"event": "offline", "at": 499}))
        self.assertFalse(R({"event": "offline", "at": 500}))
        self.assertTrue(R({"event": "undo", "order_id": "o000001", "at": 499}))
        self.assertFalse(R({"event": "picked_up", "order_id": "o000001", "at": 100}))  # late stop report fine
        core.report(st, "c1", {"event": "offline", "at": 600})
        self.assertTrue(R({"event": "picked_up", "order_id": "o000001", "at": 599}))   # R20


class UndoTest(B4):
    caps = (3, 1)

    def test_refusal_order(self):
        st = self.st
        U = lambda oid, at: core.report(st, "c1", {"event": "undo", "order_id": oid, "at": at})
        self.place(at=0, pairs=[("c1", "o000001")])
        with self.assertRaises(Refusal) as e:
            U("o000001", 10)                                   # no report yet
        self.assertEqual(e.exception.code, "wrong_state")
        self.rep("c1", "picked_up", "o000001", 600)
        with self.assertRaises(Refusal) as e:
            U("o999999", 610)
        self.assertEqual(e.exception.code, "wrong_order")
        U("o000001", 610)
        with self.assertRaises(Refusal) as e:
            U("o000001", 620)                                  # last report was undo
        self.assertEqual(e.exception.code, "wrong_state")
        core.report(st, "c1", {"event": "offline", "at": 630})
        with self.assertRaises(Refusal) as e:
            U("o000001", 640)                                  # last report was offline
        self.assertEqual(e.exception.code, "wrong_state")

    def test_undo_delivered_restores_everything(self):
        st = self.st
        self.place(at=0, drop=(30, 18), pairs=[("c1", "o000001")])
        self.place(at=0, drop=(10, 52), pairs=[("c1", "o000002")])
        self.tick(1, routes={"c1": [S("o000001", "pickup"), S("o000002", "pickup"),
                                    S("o000001", "dropoff"), S("o000002", "dropoff")]})
        self.rep("c1", "picked_up", "o000001", 600)
        self.rep("c1", "picked_up", "o000002", 600)
        before_doc = json.loads(self.snap())
        self.place(at=600)
        self.rep("c1", "delivered", "o000001", 1000, pairs=[("c1", "o000003")])   # o3 dispatched in its response
        self.assertEqual(st.couriers["c1"]["delivered_count"], 1)
        self.assertEqual(st.pay["o000002"], 130)
        _, b = core.report(st, "c1", {"event": "undo", "order_id": "o000001", "at": 1010})
        c = st.couriers["c1"]
        o1 = st.orders["o000001"]
        self.assertEqual((o1["status"], o1["delivered_at"]), ("picked_up", None))
        self.assertEqual(c["order_ids"], ["o000001", "o000002"])          # back in its place
        self.assertEqual(c["route"][0], S("o000001", "dropoff"))
        self.assertEqual(c["delivered_count"], 0)
        self.assertEqual(core.list_ledger(st)["entries"], [])
        self.assertEqual((st.pay["o000001"], st.pay["o000002"]), (0, 0))
        self.assertEqual(c["location"], {"x": 10, "y": 12})
        self.assertEqual(st.orders["o000003"]["status"], "placed")       # dispatched since -> placed
        self.assertEqual((c["depart_at"], c["depart_from"]), (1010, {"x": 10, "y": 12}))
        self.assertEqual([ev[1] for ev in st.history["o000001"]], ["placed", "dispatched", "picked_up"])
        self.assertEqual(st.history["o000003"][-1], [1010, "returned", "c1"])
        s = core.summary(st)
        self.assertEqual((s["delivered"], s["restaurant_total"], s["courier_total"]), (0, 0, 0))
        self.assertEqual(c["last_report"], {"event": "undo", "at": 1010})
        self.assertEqual(st.last_events, [("undo", "c1", S("o000001", "dropoff"), ["o000003"])])
        del before_doc

    def test_undo_pickup_and_pin(self):
        st = self.st
        self.place(at=0, pairs=[("c1", "o000001")])
        self.place(at=0, pairs=[("c1", "o000002")])
        self.rep("c1", "picked_up", "o000001", 600)
        # undo: the stop must be first again; a policy route starting elsewhere is ignored
        bad = [S("o000002", "pickup"), S("o000001", "pickup"), S("o000001", "dropoff"), S("o000002", "dropoff")]
        self.pol.routes = {"c1": bad}
        _, b = core.report(st, "c1", {"event": "undo", "order_id": "o000001", "at": 700})
        self.assertEqual(b["courier"]["route"][0], S("o000001", "pickup"))
        self.assertEqual(st.orders["o000001"]["status"], "dispatched")
        self.assertIsNone(st.orders["o000001"]["picked_up_at"])
        self.assertEqual(st.orders["o000002"]["status"], "dispatched")  # dispatched before the report: kept
        # next report of that same stop is accepted
        self.rep("c1", "picked_up", "o000001", 800)


class ReplayTest4(B4):
    caps = (3, 1)

    def test_all_new_state_survives_deltas(self):
        st = self.st
        snap = json.loads(self.snap())
        st.take_changes()
        ds = []
        self.place2(at=0, pairs=[("c1", "o000001")]); ds.append(st.take_changes())
        self.place(at=0); ds.append(st.take_changes())
        self.cancel("o000002", 5); ds.append(st.take_changes())
        self.rep("c1", "picked_up", "o000001", 700); ds.append(st.take_changes())
        self.rep("c1", "second_picked_up", "o000001", 900); ds.append(st.take_changes())
        self.rep("c1", "delivered", "o000001", 1300); ds.append(st.take_changes())
        core.report(st, "c1", {"event": "undo", "order_id": "o000001", "at": 1310}); ds.append(st.take_changes())
        core.report(st, "c1", {"event": "offline", "at": 1320}); ds.append(st.take_changes())
        r = core.State.from_doc(snap)
        for d in ds:
            r.apply_changes(json.loads(json.dumps(d)))
        self.assertEqual(json.dumps(r.to_doc(), sort_keys=True), self.snap())
        self.assertEqual(core.summary(r), core.summary(st))
        r2 = core.State.from_doc(json.loads(self.snap()))
        self.assertEqual(core.summary(r2), core.summary(st))


if __name__ == "__main__":
    unittest.main()
