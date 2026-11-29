"""Unit tests for app/core.py (Builder B). Run: cd stage-1 && python3.12 -m unittest discover -s tests_b -t ."""
import json
import types
import unittest
from unittest import mock

from app import core, policy_select
from app.core import Refusal


def world(n_couriers=2, prep=600):
    return {
        "restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": prep},
                        {"restaurant_id": "r2", "location": {"x": 100, "y": 100}, "prep_seconds": 300}],
        "couriers": [{"courier_id": f"c{i}", "location": {"x": 3 * i, "y": 40}, "token": f"tc{i}"}
                     for i in range(1, n_couriers + 1)],
        "customers": [{"customer_id": "u1", "token": "tu1"}, {"customer_id": "u2", "token": "tu2"}],
        "ops_token": "tops",
    }


class Stub:
    """A policy that accepts everything and dispatches what the test tells it to."""
    def __init__(self, accept=True):
        self.accept = accept
        self.pairs = []

    def module(self):
        return types.SimpleNamespace(admit=lambda st, o, at: self.accept,
                                     plan=lambda st, at: list(self.pairs))


class Base(unittest.TestCase):
    def setUp(self):
        self.pol = Stub()
        p = mock.patch.object(policy_select, "get", side_effect=lambda: self.pol.module())
        p.start()
        self.addCleanup(p.stop)
        self.st = core.reset(world())

    def place(self, at=100, rid="r1", drop=(30, 18), price=8400, cust="u1"):
        return core.place_order(self.st, cust, {"restaurant_id": rid, "dropoff": {"x": drop[0], "y": drop[1]},
                                                "price": price, "at": at})


class ResetTest(Base):
    def test_seeded_state(self):
        st = self.st
        self.assertEqual(st.max_at, 0)
        self.assertEqual(st.orders, {})
        self.assertEqual(st.couriers["c1"], {"courier_id": "c1", "status": "idle", "location": {"x": 3, "y": 40},
                                             "order_id": None, "delivered_count": 0})
        self.assertEqual(st.tokens["tc1"], ("courier", "c1"))
        self.assertEqual(st.tokens["tu2"], ("customer", "u2"))
        self.assertEqual(st.tokens["tops"], ("ops", "ops"))

    def test_duplicates_and_empty(self):
        cases = []
        w = world(); w["restaurants"][1]["restaurant_id"] = "r1"; cases.append(w)
        w = world(); w["couriers"][1]["courier_id"] = "c1"; cases.append(w)
        w = world(); w["customers"][1]["customer_id"] = "u1"; cases.append(w)
        w = world(); w["customers"][1]["token"] = "tu1"; cases.append(w)
        w = world(); w["customers"][0]["token"] = "tc1"; cases.append(w)
        w = world(); w["ops_token"] = "tu1"; cases.append(w)
        w = world(); w["ops_token"] = ""; cases.append(w)
        w = world(); w["couriers"][0]["courier_id"] = ""; cases.append(w)
        for w in cases:
            with self.assertRaises(Refusal) as e:
                core.reset(w)
            self.assertEqual((e.exception.status, e.exception.code), (422, "validation_failed"))

    def test_empty_state_constructor(self):
        st = core.State()
        self.assertEqual(core.summary(st)["accepted"], 0)


class OrderTest(Base):
    def test_accepted_order_object(self):
        status, body = self.place(at=3605)
        self.assertEqual(status, 201)
        o = body["order"]
        self.assertEqual(o, {
            "order_id": "o000001", "customer_id": "u1", "restaurant_id": "r1", "dropoff": {"x": 30, "y": 18},
            "price": 8400, "status": "placed", "placed_at": 3605, "ready_at": 4205,
            "promised_by": 4205 + 20 * (20 + 6) + 900, "courier_id": None, "dispatched_at": None,
            "picked_up_at": None, "delivered_at": None})
        self.assertEqual(body["dispatches"], [])
        self.assertEqual(self.st.max_at, 3605)
        self.assertEqual(self.place(at=3606)[1]["order"]["order_id"], "o000002")

    def test_refusal_changes_nothing(self):
        self.pol.accept = False
        before = json.dumps(self.st.to_doc(), sort_keys=True)
        with self.assertRaises(Refusal) as e:
            self.place(at=50)
        self.assertEqual((e.exception.status, e.exception.code), (409, "no_capacity"))
        self.assertEqual(json.dumps(self.st.to_doc(), sort_keys=True), before)
        self.pol.accept = True
        self.assertEqual(self.place(at=60)[1]["order"]["order_id"], "o000001")

    def test_unknown_restaurant(self):
        with self.assertRaises(Refusal) as e:
            self.place(rid="nope")
        self.assertEqual(e.exception.status, 422)

    def test_own_dispatch_shown(self):
        self.pol.pairs = [("c1", "o000001")]
        status, body = self.place(at=10)
        self.assertEqual(body["dispatches"], [{"courier_id": "c1", "order_id": "o000001"}])
        self.assertEqual(body["order"]["status"], "dispatched")
        self.assertEqual(body["order"]["courier_id"], "c1")
        self.assertEqual(body["order"]["dispatched_at"], 10)
        self.assertEqual(self.st.couriers["c1"]["status"], "to_pickup")
        self.assertEqual(self.st.couriers["c1"]["order_id"], "o000001")


class DispatchRulesTest(Base):
    def test_invalid_pairs_dropped(self):
        self.place(at=10); self.place(at=11)
        self.pol.pairs = [("c1", "o000001"), ("c1", "o000002"), ("c2", "o000001"), ("zz", "o000002"),
                          ("c2", "nope"), ("c2", "o000002"), "garbage"]
        _, body = core.tick(self.st, {"at": 20})
        self.assertEqual(body["dispatches"], [{"courier_id": "c1", "order_id": "o000001"},
                                              {"courier_id": "c2", "order_id": "o000002"}])
        self.pol.pairs = [("c1", "o000002")]  # courier busy, order dispatched
        self.assertEqual(core.tick(self.st, {"at": 30})[1]["dispatches"], [])

    def test_guard_dispatches_overdue(self):
        self.place(at=0)  # promised_by = 600 + 520 + 900 = 2020
        pb = self.st.orders["o000001"]["promised_by"]
        self.assertEqual(core.tick(self.st, {"at": pb - 1})[1]["dispatches"], [])
        d = core.tick(self.st, {"at": pb})[1]["dispatches"]  # R2: promised_by <= at
        # c1 at (3,40), c2 at (6,40); r1 at (10,12): c2 is nearer
        self.assertEqual(d, [{"courier_id": "c2", "order_id": "o000001"}])

    def test_guard_order_and_tie(self):
        self.st = core.reset({**world(), "couriers": [
            {"courier_id": "c2", "location": {"x": 10, "y": 13}, "token": "a"},
            {"courier_id": "c1", "location": {"x": 10, "y": 11}, "token": "b"}]})
        self.place(at=0, drop=(50, 50))   # o1, later promised_by
        self.place(at=0, drop=(10, 12))   # o2, earlier promised_by
        self.place(at=0, drop=(10, 12))   # o3, same promised_by as o2
        d = core.tick(self.st, {"at": 5000})[1]["dispatches"]
        self.assertEqual(d, [{"courier_id": "c1", "order_id": "o000002"},
                             {"courier_id": "c2", "order_id": "o000003"}])

    def test_guard_after_policy_and_no_double(self):
        self.place(at=0); self.place(at=0, drop=(11, 12))
        self.pol.pairs = [("c1", "o000001")]
        d = core.tick(self.st, {"at": 9000})[1]["dispatches"]
        self.assertEqual(d, [{"courier_id": "c1", "order_id": "o000001"},
                             {"courier_id": "c2", "order_id": "o000002"}])


class ReportTableTest(Base):
    """§7 table, every cell: event × courier state × order match × ready."""

    def make(self, state):
        """Courier c1 in `state` with its own order o000001; o000002 is c2's order."""
        self.pol.pairs = [("c1", "o000001")]
        self.place(at=0)
        self.pol.pairs = [("c2", "o000002")]
        self.place(at=0)
        self.pol.pairs = []
        if state == "idle":
            self.st = core.reset(world())
            self.pol.pairs = [("c2", "o000001")]
            self.place(at=0)
            self.pol.pairs = []
        elif state in ("to_dropoff",):
            core.report(self.st, "c1", {"event": "picked_up", "order_id": "o000001", "at": 600})

    def expect(self, body, code):
        before = json.dumps(self.st.to_doc(), sort_keys=True)
        if code is None:
            return core.report(self.st, "c1", body)
        with self.assertRaises(Refusal) as e:
            core.report(self.st, "c1", body)
        self.assertEqual((e.exception.status, e.exception.code), (409, code))
        self.assertEqual(json.dumps(self.st.to_doc(), sort_keys=True), before)

    def test_every_cell(self):
        # (courier state, event, which order, at) -> expected refusal code or None (accepted)
        table = []
        for state in ("idle", "to_pickup", "to_dropoff"):
            for event in ("picked_up", "delivered"):
                for which in ("own", "other", "unknown"):
                    for at in (599, 600):
                        if state == "idle" or which != "own":
                            exp = "wrong_order"
                        elif (event == "picked_up") != (state == "to_pickup"):
                            exp = "wrong_state"
                        elif event == "picked_up" and at < 600:
                            exp = "not_ready"
                        else:
                            exp = None
                        table.append((state, event, which, at, exp))
        for state, event, which, at, exp in table:
            with self.subTest(state=state, event=event, which=which, at=at):
                self.st = core.reset(world())
                self.make(state)
                oid = {"own": "o000001", "other": "o000002", "unknown": "o999999"}[which]
                if state == "idle":
                    oid = {"own": "o000001", "other": "o000001", "unknown": "o999999"}[which]
                at2 = at if state != "to_dropoff" else at + 600
                r = self.expect({"event": event, "order_id": oid, "at": at2}, exp)
                if exp is None:
                    status, body = r
                    self.assertEqual(status, 200)
                    o = self.st.orders["o000001"]
                    c = body["courier"]
                    if event == "picked_up":
                        self.assertEqual((o["status"], o["picked_up_at"]), ("picked_up", at2))
                        self.assertEqual((c["status"], c["location"], c["order_id"]),
                                         ("to_dropoff", {"x": 10, "y": 12}, "o000001"))
                    else:
                        self.assertEqual((o["status"], o["delivered_at"]), ("delivered", at2))
                        self.assertEqual((c["status"], c["location"], c["order_id"], c["delivered_count"]),
                                         ("idle", {"x": 30, "y": 18}, None, 1))
                        self.assertEqual(len(self.st.ledger), 1)

    def test_delivered_courier_redispatched_and_shown(self):
        self.pol.pairs = [("c1", "o000001")]
        self.place(at=0)
        self.pol.pairs = []
        self.place(at=1)
        core.report(self.st, "c1", {"event": "picked_up", "order_id": "o000001", "at": 600})
        self.pol.pairs = [("c1", "o000002")]
        _, body = core.report(self.st, "c1", {"event": "delivered", "order_id": "o000001", "at": 1200})
        self.assertEqual(body["dispatches"], [{"courier_id": "c1", "order_id": "o000002"}])
        self.assertEqual(body["courier"]["status"], "to_pickup")
        self.assertEqual(body["courier"]["order_id"], "o000002")
        self.assertEqual(body["courier"]["delivered_count"], 1)


class MoneyTest(Base):
    def test_split_example(self):
        # §9 example: price 8400, restaurant 5880, courier 860 (26 blocks), platform 1660
        self.assertEqual(core.split(8400, {"x": 10, "y": 12}, {"x": 30, "y": 18}), (5880, 860, 1660))

    def test_split_courier_capped(self):
        r, c, p = core.split(1000, {"x": 0, "y": 0}, {"x": 399, "y": 399})
        self.assertEqual((r, c, p), (700, 300, 0))
        for price in (1000, 1001, 1234, 99999, 100000):
            self.assertEqual(sum(core.split(price, {"x": 1, "y": 2}, {"x": 40, "y": 9})), price)

    def order(self, status, delivered_at=None, price=1000, pb=1000):
        return {"status": status, "delivered_at": delivered_at, "price": price, "promised_by": pb}

    def test_value_table_every_row(self):
        v = core.order_value
        self.assertEqual(v(self.order("delivered", 1000), 0), 1000)          # late = 0
        self.assertEqual(v(self.order("delivered", 1), 0), 1000)             # early
        self.assertEqual(v(self.order("delivered", 1001), 0), 1000 * 1799 // 1800)
        self.assertEqual(v(self.order("delivered", 1001, price=999), 0), 999 * 1799 // 1800)
        self.assertEqual(v(self.order("delivered", 2800), 0), 0)             # late = 1800
        self.assertEqual(v(self.order("delivered", 2801, price=1001), 0), -500)  # late > 1800
        for st in ("placed", "dispatched", "picked_up"):
            self.assertIsNone(v(self.order(st, price=1001), 2800))           # not past pb + 1800
            self.assertEqual(v(self.order(st, price=1001), 2801), -500)

    def test_summary_and_ledger(self):
        self.pol.pairs = [("c1", "o000001")]
        self.place(at=0, price=8400)                          # pb 2020
        self.pol.pairs = []
        self.place(at=0, price=3001)                          # o2 pb 2020, never delivered
        core.report(self.st, "c1", {"event": "picked_up", "order_id": "o000001", "at": 600})
        core.report(self.st, "c1", {"event": "delivered", "order_id": "o000001", "at": 2120})  # late 100
        s = core.summary(self.st)
        v1 = 8400 * 1700 // 1800
        self.assertEqual(s, {"at": 2120, "accepted": 2, "delivered": 1, "value": v1,
                             "restaurant_total": 5880, "courier_total": 860, "platform_total": 1660})
        # the guard dispatched o2 to c2 at 2120; make it overdue by 1800 + 1
        core.tick(self.st, {"at": 2020 + 1800})
        self.assertEqual(core.summary(self.st)["value"], v1)
        core.tick(self.st, {"at": 2020 + 1801})
        self.assertEqual(core.summary(self.st)["value"], v1 - 1500)
        self.assertEqual(core.list_ledger(self.st)["entries"], [
            {"order_id": "o000001", "courier_id": "c1", "restaurant_id": "r1", "price": 8400,
             "restaurant": 5880, "courier": 860, "platform": 1660}])


class ListTest(Base):
    def test_orders_paging_status_after(self):
        for i in range(7):
            self.place(at=i)
        self.pol.pairs = [("c1", "o000003")]
        core.tick(self.st, {"at": 10})
        r = core.list_orders(self.st, None, 3, None)
        self.assertEqual([o["order_id"] for o in r["orders"]], ["o000001", "o000002", "o000003"])
        self.assertTrue(r["has_more"])
        r = core.list_orders(self.st, None, 3, "o000006")
        self.assertEqual(([o["order_id"] for o in r["orders"]], r["has_more"]), (["o000007"], False))
        r = core.list_orders(self.st, "placed", 50, "o000002")
        self.assertEqual([o["order_id"] for o in r["orders"]], ["o000004", "o000005", "o000006", "o000007"])
        r = core.list_orders(self.st, "dispatched", 1, None)
        self.assertEqual(([o["order_id"] for o in r["orders"]], r["has_more"]), (["o000003"], False))
        r = core.list_orders(self.st, "placed", 6, None)
        self.assertEqual((len(r["orders"]), r["has_more"]), (6, False))
        for bad in ({"status": "lost"}, {"after": "o999999"}):
            with self.assertRaises(Refusal) as e:
                core.list_orders(self.st, bad.get("status"), 50, bad.get("after"))
            self.assertEqual(e.exception.status, 422)

    def test_ledger_paging(self):
        for i in range(3):
            self.pol.pairs = [("c1", f"o00000{i + 1}")]
            self.place(at=1000 * i)
            core.report(self.st, "c1", {"event": "picked_up", "order_id": f"o00000{i + 1}", "at": 1000 * i + 600})
            self.pol.pairs = []
            core.report(self.st, "c1", {"event": "delivered", "order_id": f"o00000{i + 1}", "at": 1000 * i + 900})
        r = core.list_ledger(self.st, 2, None)
        self.assertEqual(([e["order_id"] for e in r["entries"]], r["has_more"]), (["o000001", "o000002"], True))
        r = core.list_ledger(self.st, 2, "o000002")
        self.assertEqual(([e["order_id"] for e in r["entries"]], r["has_more"]), (["o000003"], False))
        self.place(at=5000)
        with self.assertRaises(Refusal):
            core.list_ledger(self.st, 2, "o000004")  # known order, not in the ledger

    def test_reads_are_copies(self):
        self.place(at=0)
        self.assertEqual(core.get_order(self.st, "nope"), None)
        self.assertEqual(core.get_courier(self.st, "nope"), None)
        o = core.get_order(self.st, "o000001")
        o["dropoff"]["x"] = 999
        self.assertEqual(self.st.orders["o000001"]["dropoff"]["x"], 30)


class ReplayTest(Base):
    def test_snapshot_plus_deltas_equals_state(self):
        snap = json.loads(json.dumps(self.st.to_doc()))
        self.st.take_changes()
        deltas = []
        self.pol.pairs = [("c1", "o000001")]
        self.place(at=0); deltas.append(self.st.take_changes())
        self.pol.pairs = []
        self.place(at=5); deltas.append(self.st.take_changes())
        core.report(self.st, "c1", {"event": "picked_up", "order_id": "o000001", "at": 600})
        deltas.append(self.st.take_changes())
        self.st.policy["x"] = [1, 2]
        core.report(self.st, "c1", {"event": "delivered", "order_id": "o000001", "at": 900})
        deltas.append(self.st.take_changes())
        core.tick(self.st, {"at": 9000}); deltas.append(self.st.take_changes())
        r = core.State.from_doc(snap)
        for d in deltas:
            r.apply_changes(json.loads(json.dumps(d)))
        self.assertEqual(json.dumps(r.to_doc()), json.dumps(self.st.to_doc()))
        self.assertEqual(core.summary(r), core.summary(self.st))
        self.assertEqual(core.list_orders(r, "placed", 50, None), core.list_orders(self.st, "placed", 50, None))
        self.assertEqual(core.list_ledger(r, 50, None), core.list_ledger(self.st, 50, None))
        r2 = core.State.from_doc(json.loads(json.dumps(self.st.to_doc())))
        self.assertEqual(core.summary(r2), core.summary(self.st))


if __name__ == "__main__":
    unittest.main()
