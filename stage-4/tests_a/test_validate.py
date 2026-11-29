"""§4/§6/§7/§8/§10 body, header and query validation: each field × each fault."""
import copy
import json
import unittest

from app import validate as v
from app.validate import Invalid

RESTAURANTS = {"r1": {"prep_seconds": 600}}
GOOD_ORDER = {"restaurant_id": "r1", "dropoff": {"x": 30, "y": 18}, "price": 8400, "at": 3605}
GOOD_REPORT = {"event": "picked_up", "order_id": "o000001", "at": 4300}
GOOD_RESET = {
    "restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600}],
    "couriers": [{"courier_id": "c1", "location": {"x": 3, "y": 40}, "token": "k1"}],
    "customers": [{"customer_id": "u1", "token": "t1"}],
    "ops_token": "op",
}
BAD_TYPES = [None, True, 1.5, "1", [], {}]


def mutated(doc, path, value=..., delete=False, extra=None):
    d = copy.deepcopy(doc)
    tgt = d
    for p in path[:-1]:
        tgt = tgt[p]
    if delete:
        del tgt[path[-1]]
    elif extra is not None:
        tgt[path[-1]][extra] = 1
    else:
        tgt[path[-1]] = value
    return d


class Bodies(unittest.TestCase):
    def bad(self, fn, doc, *a):
        with self.assertRaises(Invalid):
            fn(doc, *a)

    def test_parse_json(self):
        for raw in (b"", b"{", b"nope", b"\xff", b"NaN", b'{"a": Infinity}'):
            with self.subTest(raw=raw):
                with self.assertRaises(Invalid):
                    v.parse_json(raw)
        self.assertEqual(v.parse_json(b'{"a":1}'), {"a": 1})

    def test_order(self):
        v.order_body(copy.deepcopy(GOOD_ORDER), RESTAURANTS)
        self.bad(v.order_body, [], RESTAURANTS)
        self.bad(v.order_body, mutated(GOOD_ORDER, ["extra"], 1), RESTAURANTS)
        self.bad(v.order_body, mutated(GOOD_ORDER, ["dropoff"], extra="z"), RESTAURANTS)
        for f in GOOD_ORDER:
            self.bad(v.order_body, mutated(GOOD_ORDER, [f], delete=True), RESTAURANTS)
            for t in BAD_TYPES:
                with self.subTest(f=f, t=t):
                    self.bad(v.order_body, mutated(GOOD_ORDER, [f], t), RESTAURANTS)
        self.bad(v.order_body, mutated(GOOD_ORDER, ["restaurant_id"], "r2"), RESTAURANTS)
        for f in ("x", "y"):
            self.bad(v.order_body, mutated(GOOD_ORDER, ["dropoff", f], delete=True), RESTAURANTS)
            for bad in (-1, 400, 1.0, True, "1", None):
                self.bad(v.order_body, mutated(GOOD_ORDER, ["dropoff", f], bad), RESTAURANTS)
            for ok in (0, 399):
                v.order_body(mutated(GOOD_ORDER, ["dropoff", f], ok), RESTAURANTS)
        for bad in (999, 100001, 0, -5, 1000.0):
            self.bad(v.order_body, mutated(GOOD_ORDER, ["price"], bad), RESTAURANTS)
        for ok in (1000, 100000):
            v.order_body(mutated(GOOD_ORDER, ["price"], ok), RESTAURANTS)
        self.bad(v.order_body, mutated(GOOD_ORDER, ["at"], -1), RESTAURANTS)
        v.order_body(mutated(GOOD_ORDER, ["at"], 0), RESTAURANTS)

    def test_report(self):
        v.report_body(copy.deepcopy(GOOD_REPORT))
        v.report_body(mutated(GOOD_REPORT, ["event"], "delivered"))
        v.report_body(mutated(GOOD_REPORT, ["order_id"], "unknown-is-a-state-error"))
        self.bad(v.report_body, mutated(GOOD_REPORT, ["x"], 1))
        for f in GOOD_REPORT:
            self.bad(v.report_body, mutated(GOOD_REPORT, [f], delete=True))
            for t in BAD_TYPES:
                if t == "1" and f == "order_id":
                    continue  # any string is a valid order_id shape
                with self.subTest(f=f, t=t):
                    self.bad(v.report_body, mutated(GOOD_REPORT, [f], t))
        self.bad(v.report_body, mutated(GOOD_REPORT, ["event"], "dispatched"))
        self.bad(v.report_body, mutated(GOOD_REPORT, ["at"], -1))

    def test_tick(self):
        v.tick_body({"at": 0})
        v.tick_body({"at": 86400})
        for bad in ({}, {"at": -1}, {"at": 1.0}, {"at": True}, {"at": "1"}, {"at": 1, "x": 2}, [], None):
            self.bad(v.tick_body, bad)

    def test_reset(self):
        v.reset_body(copy.deepcopy(GOOD_RESET))
        v.reset_body({"restaurants": [], "couriers": [], "customers": [], "ops_token": "o"})
        self.bad(v.reset_body, mutated(GOOD_RESET, ["x"], 1))
        for f in GOOD_RESET:
            self.bad(v.reset_body, mutated(GOOD_RESET, [f], delete=True))
            for t in BAD_TYPES + [""]:
                if (f != "ops_token" and t == []) or (f == "ops_token" and t == "1"):
                    continue
                with self.subTest(f=f, t=t):
                    self.bad(v.reset_body, mutated(GOOD_RESET, [f], t))
        for kind, item in (("restaurants", GOOD_RESET["restaurants"][0]), ("couriers", GOOD_RESET["couriers"][0]),
                           ("customers", GOOD_RESET["customers"][0])):
            self.bad(v.reset_body, mutated(GOOD_RESET, [kind, 0, "zz"], 1))
            for f in item:
                self.bad(v.reset_body, mutated(GOOD_RESET, [kind, 0, f], delete=True))
                for t in BAD_TYPES + [""]:
                    if t == "1" and f != "location" and f != "prep_seconds":
                        continue  # a non-empty string is a valid id/token
                    with self.subTest(kind=kind, f=f, t=t):
                        self.bad(v.reset_body, mutated(GOOD_RESET, [kind, 0, f], t))
        self.bad(v.reset_body, mutated(GOOD_RESET, ["restaurants", 0, "prep_seconds"], -1))
        self.bad(v.reset_body, mutated(GOOD_RESET, ["couriers", 0, "location", "x"], 400))
        # uniqueness: ids within a kind, tokens anywhere
        dup = copy.deepcopy(GOOD_RESET)
        dup["restaurants"].append(copy.deepcopy(dup["restaurants"][0]))
        self.bad(v.reset_body, dup)
        dup = copy.deepcopy(GOOD_RESET)
        dup["couriers"].append({"courier_id": "c1", "location": {"x": 1, "y": 1}, "token": "k2"})
        self.bad(v.reset_body, dup)
        dup = copy.deepcopy(GOOD_RESET)
        dup["customers"].append({"customer_id": "u1", "token": "t2"})
        self.bad(v.reset_body, dup)
        for tok in ("k1", "t1"):
            self.bad(v.reset_body, mutated(GOOD_RESET, ["ops_token"], tok))
        self.bad(v.reset_body, mutated(GOOD_RESET, ["customers", 0, "token"], "k1"))


class Stage2(unittest.TestCase):
    def test_capacity(self):
        for ok in (1, 2, 3, 4):
            v.reset_body(mutated(GOOD_RESET, ["couriers", 0, "capacity"], ok))
        v.reset_body(copy.deepcopy(GOOD_RESET))  # absent → default 1 (core)
        for bad in (0, 5, -1, True, False, 1.0, 2.5, "2", None, [], {}):
            with self.subTest(bad=bad):
                with self.assertRaises(Invalid):
                    v.reset_body(mutated(GOOD_RESET, ["couriers", 0, "capacity"], bad))
        with self.assertRaises(Invalid):  # capacity is a courier field only
            v.reset_body(mutated(GOOD_RESET, ["customers", 0, "capacity"], 2))

    def test_as_of(self):
        self.assertIsNone(v.as_of_param({}, 100))
        for ok, n in (("0", 0), ("100", 100), ("57", 57), ("007", 7)):
            self.assertEqual(v.as_of_param({"as_of": [ok]}, 100), n)
        for bad in ("101", "-1", "+5", "", " 5", "5 ", "1.0", "1e2", "x", "٣", "0x10"):
            with self.subTest(bad=bad):
                with self.assertRaises(Invalid):
                    v.as_of_param({"as_of": [bad]}, 100)
        with self.assertRaises(Invalid):
            v.as_of_param({"as_of": ["1", "2"]}, 100)
        self.assertEqual(v.as_of_param({"as_of": ["0"]}, 0), 0)


class Stage3(unittest.TestCase):
    def test_traffic(self):
        ok = [[{"from": 0, "seconds_per_block": 20}],
              [{"from": 0, "seconds_per_block": 5}, {"from": 14400, "seconds_per_block": 120},
               {"from": 21600, "seconds_per_block": 20}]]
        for t in ok:
            v.reset_body(mutated(GOOD_RESET, ["traffic"], t))
        bad = [[], None, {}, "x", [{"from": 1, "seconds_per_block": 20}],
               [{"from": 0, "seconds_per_block": 4}], [{"from": 0, "seconds_per_block": 121}],
               [{"from": 0, "seconds_per_block": 20.0}], [{"from": 0, "seconds_per_block": True}],
               [{"from": 0, "seconds_per_block": "20"}], [{"from": 0}], [{"seconds_per_block": 20}],
               [{"from": 0, "seconds_per_block": 20, "x": 1}],
               [{"from": 0, "seconds_per_block": 20}, {"from": 0, "seconds_per_block": 30}],
               [{"from": 0, "seconds_per_block": 20}, {"from": 600, "seconds_per_block": 30},
                {"from": 300, "seconds_per_block": 30}],
               [{"from": 0, "seconds_per_block": 20}, {"from": -5, "seconds_per_block": 30}],
               [{"from": 0.0, "seconds_per_block": 20}], [{"from": False, "seconds_per_block": 20}], [1]]
        for t in bad:
            with self.subTest(t=t):
                with self.assertRaises(Invalid):
                    v.reset_body(mutated(GOOD_RESET, ["traffic"], t))

    def test_shift(self):
        for ok in ({"start": 0, "end": 1}, {"start": 3600, "end": 28800}):
            v.reset_body(mutated(GOOD_RESET, ["couriers", 0, "shift"], ok))
        for bad in ({"start": 5, "end": 5}, {"start": 6, "end": 5}, {"start": -1, "end": 5}, {"start": 0},
                    {"end": 5}, {"start": 0, "end": 5, "x": 1}, {"start": 0.0, "end": 5}, {"start": 0, "end": "5"},
                    {"start": True, "end": 5}, None, [], 5):
            with self.subTest(bad=bad):
                with self.assertRaises(Invalid):
                    v.reset_body(mutated(GOOD_RESET, ["couriers", 0, "shift"], bad))
        with self.assertRaises(Invalid):
            v.reset_body(mutated(GOOD_RESET, ["customers", 0, "shift"], {"start": 0, "end": 5}))

    def test_scheduled_for(self):
        rest = {"r1": {"prep_seconds": 600}}
        for ok in (3605 + 600, 3605 + 601, 86400 * 3):
            v.order_body(mutated(GOOD_ORDER, ["scheduled_for"], ok), rest)
        v.order_body(copy.deepcopy(GOOD_ORDER), rest)
        for bad in (3605 + 599, 3605, 0, -1, None, 4205.0, "4205", True, [], {}):
            with self.subTest(bad=bad):
                with self.assertRaises(Invalid):
                    v.order_body(mutated(GOOD_ORDER, ["scheduled_for"], bad), rest)


class Stage4(unittest.TestCase):
    def test_report_events(self):
        for ev in ("picked_up", "second_picked_up", "delivered", "undo"):
            v.report_body({"event": ev, "order_id": "o1", "at": 5})
            for bad in ({"event": ev, "at": 5}, {"event": ev, "order_id": 7, "at": 5},
                        {"event": ev, "order_id": "o1", "at": 5, "x": 1}):
                with self.subTest(ev=ev, bad=bad):
                    with self.assertRaises(Invalid):
                        v.report_body(bad)
        v.report_body({"event": "offline", "at": 0})
        for bad in ({"event": "offline", "order_id": "o1", "at": 5}, {"event": "offline", "order_id": None, "at": 5},
                    {"event": "offline"}, {"event": "offline", "at": -1}, {"event": "offline", "at": 1.5},
                    {"event": "online", "at": 5}, {"event": "cancelled", "order_id": "o1", "at": 5},
                    {"at": 5}, {"event": None, "at": 5}, [], None):
            with self.subTest(bad=bad):
                with self.assertRaises(Invalid):
                    v.report_body(bad)

    def test_second_restaurant(self):
        rest = {"r1": {"prep_seconds": 600}, "r2": {"prep_seconds": 300}}
        v.order_body(mutated(GOOD_ORDER, ["second_restaurant_id"], "r2"), rest)
        for bad in ("r1", "r9", "", None, 2, ["r2"]):
            with self.subTest(bad=bad):
                with self.assertRaises(Invalid):
                    v.order_body(mutated(GOOD_ORDER, ["second_restaurant_id"], bad), rest)

    def test_status_cancelled(self):
        self.assertEqual(v.status_param({"status": ["cancelled"]}), "cancelled")


class HeaderAndQuery(unittest.TestCase):
    def test_idempotency_key(self):
        for bad in (None, "", "x" * 201):
            with self.assertRaises(Invalid):
                v.idempotency_key(bad)
        for ok in ("k", "x" * 200):
            self.assertEqual(v.idempotency_key(ok), ok)

    def test_limit(self):
        self.assertEqual(v.limit_param({}), 50)
        for ok in ("1", "200", "73"):
            self.assertEqual(v.limit_param({"limit": [ok]}), int(ok))
        for bad in ("0", "201", "-1", "", "1.5", "abc", "+5", " 5", "٣"):
            with self.subTest(bad=bad):
                with self.assertRaises(Invalid):
                    v.limit_param({"limit": [bad]})
        with self.assertRaises(Invalid):
            v.limit_param({"limit": ["5", "6"]})

    def test_status(self):
        self.assertIsNone(v.status_param({}))
        for s in ("placed", "dispatched", "picked_up", "delivered"):
            self.assertEqual(v.status_param({"status": [s]}), s)
        for bad in ("", "idle", "PLACED", "refused"):
            with self.assertRaises(Invalid):
                v.status_param({"status": [bad]})


if __name__ == "__main__":
    unittest.main()
