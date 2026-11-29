"""§3, §4, §5, §10, §11, §2 durability through real HTTP against an in-process server."""
import copy
import json
import os
import unittest

from .helpers import RESET, Svc


def code(resp):
    return resp[1]["error"]["code"] if resp[1] and "error" in resp[1] else None


class Base(unittest.TestCase):
    def setUp(self):
        self.s = Svc()
        self.assertEqual(self.s.req("POST", "/_test/reset", RESET)[0], 204)

    def tearDown(self):
        self.s.close()

    def order(self, at=100, key="o1", token="t1", price=8400, rid="r1"):
        return self.s.req("POST", "/orders", {"restaurant_id": rid, "dropoff": {"x": 30, "y": 18},
                                               "price": price, "at": at}, token=token, key=key)


class Runtime(Base):
    def test_health_and_unknown_route(self):
        self.assertEqual(self.s.req("GET", "/health")[0], 200)
        r = self.s.req("GET", "/nope", token="op")
        self.assertEqual((r[0], code(r)), (404, "not_found"))

    def test_reset_invalid_changes_nothing(self):
        o = self.order()
        self.assertEqual(o[0], 201)
        bad = copy.deepcopy(RESET)
        bad["couriers"][0]["token"] = "t1"  # duplicate token
        for body in (bad, {}, None):
            r = self.s.req("POST", "/_test/reset", body, raw=None if body is not None else b"{")
            self.assertEqual((r[0], code(r)), (422, "validation_failed"))
        self.assertEqual(self.s.req("GET", "/orders/" + o[1]["order"]["order_id"], token="op")[0], 200)

    def test_reset_clears(self):
        self.assertEqual(self.order(at=500)[0], 201)
        self.assertEqual(self.s.req("POST", "/_test/reset", RESET)[0], 204)
        self.assertEqual(self.s.req("GET", "/orders", token="op")[1], {"orders": [], "has_more": False})
        self.assertEqual(self.s.req("GET", "/summary", token="op")[1]["at"], 0)
        # same key works again after a reset (records are part of the replaced state)
        self.assertEqual(self.order(at=0)[0], 201)


class KeepAlive(Base):
    def test_no_stall_on_keep_alive(self):  # plan budget: other requests p99 <= 100 ms; a 40 ms Nagle stall per call
        import http.client
        import time
        c = http.client.HTTPConnection("127.0.0.1", self.s.port, timeout=10)
        ts = []
        for i in range(15):
            t = time.perf_counter()
            c.request("GET", "/summary", headers={"Authorization": "Bearer op"})
            r = c.getresponse()
            r.read()
            ts.append(time.perf_counter() - t)
            self.assertEqual(r.status, 200)
        c.close()
        self.assertLess(sorted(ts)[7], 0.02, ts)


class CheckOrder(Base):
    """§4: token, what the caller may do, path ids, body, repeated key, stale_time, state."""

    def test_token_before_everything(self):
        for tok in (None, "bad"):
            r = self.s.req("POST", "/orders", raw=b"{", token=tok)
            self.assertEqual((r[0], code(r)), (401, "unauthenticated"))
            r = self.s.req("GET", "/orders/nope", token=tok)
            self.assertEqual(r[0], 401)

    def test_role_before_path_and_body(self):
        r = self.s.req("POST", "/orders", raw=b"{", token="op")
        self.assertEqual((r[0], code(r)), (403, "forbidden"))
        r = self.s.req("POST", "/couriers/nope/reports", raw=b"{", token="t1")
        self.assertEqual(r[0], 403)
        r = self.s.req("POST", "/couriers/c2/reports", raw=b"{", token="k1")  # R1
        self.assertEqual(r[0], 403)
        r = self.s.req("GET", "/couriers/nope", token="k1")  # R1
        self.assertEqual(r[0], 403)
        r = self.s.req("GET", "/orders/nope", token="k1")
        self.assertEqual(r[0], 403)

    def test_path_ids(self):
        r = self.s.req("GET", "/orders/nope", token="op")
        self.assertEqual((r[0], code(r)), (404, "not_found"))
        r = self.s.req("GET", "/orders/nope", token="t1")
        self.assertEqual(r[0], 404)
        r = self.s.req("GET", "/couriers/nope", token="op")
        self.assertEqual(r[0], 404)
        o = self.order()[1]["order"]
        self.assertEqual(self.s.req("GET", "/orders/" + o["order_id"], token="t1"), (200, o))
        r = self.s.req("GET", "/orders/" + o["order_id"], token="t2")  # §5: another customer's → 404
        self.assertEqual((r[0], code(r)), (404, "not_found"))
        self.assertEqual(self.s.req("GET", "/couriers/c1", token="k1")[0], 200)
        self.assertEqual(self.s.req("GET", "/couriers/c1", token="op")[0], 200)

    def test_body_before_key_and_stale(self):
        self.assertEqual(self.order(at=1000, key="a")[0], 201)
        # bad body with a reused key and stale at → 422, not stored
        r = self.s.req("POST", "/orders", {"restaurant_id": "zz", "dropoff": {"x": 1, "y": 1}, "price": 1000,
                                           "at": 5}, token="t1", key="a")
        self.assertEqual((r[0], code(r)), (422, "validation_failed"))
        r = self.s.req("POST", "/ticks", {"at": 5}, token="op")  # missing key
        self.assertEqual((r[0], code(r)), (422, "validation_failed"))
        r = self.s.req("POST", "/ticks", {"at": 5}, token="op", key="x" * 201)
        self.assertEqual(r[0], 422)
        # 422 is not stored: same key then succeeds
        r = self.s.req("POST", "/ticks", {"at": "x"}, token="op", key="tk")
        self.assertEqual(r[0], 422)
        self.assertEqual(self.s.req("POST", "/ticks", {"at": 1000}, token="op", key="tk")[0], 200)

    def test_key_before_stale(self):
        first = self.order(at=1000, key="a")
        self.assertEqual(self.s.req("POST", "/ticks", {"at": 2000}, token="op", key="t")[0], 200)
        self.assertEqual(self.order(at=1000, key="a"), first)  # retry after at moved on
        r = self.order(at=1000, key="b")
        self.assertEqual((r[0], code(r)), (409, "stale_time"))

    def test_stale_then_state(self):
        self.assertEqual(self.s.req("POST", "/ticks", {"at": 50}, token="op", key="t")[0], 200)
        # orders and ticks: below the highest accepted at is stale_time
        r = self.s.req("POST", "/ticks", {"at": 10}, token="op", key="t-stale")
        self.assertEqual((r[0], code(r)), (409, "stale_time"))
        r = self.order(at=10, key="o-stale")
        self.assertEqual((r[0], code(r)), (409, "stale_time"))
        # stage 3 Late reports: a courier with no previous report is not stale below max_at (R16) → state check
        r = self.s.req("POST", "/couriers/c1/reports", {"event": "delivered", "order_id": "nope", "at": 10},
                       token="k1", key="r")
        self.assertEqual((r[0], code(r)), (409, "wrong_order"))
        r = self.s.req("POST", "/couriers/c1/reports", {"event": "delivered", "order_id": "nope", "at": 50},
                       token="k1", key="r2")
        self.assertEqual((r[0], code(r)), (409, "wrong_order"))
        # equal at is not stale
        self.assertEqual(self.s.req("POST", "/ticks", {"at": 50}, token="op", key="t2")[0], 200)

    def test_max_at_rises_only_on_success(self):
        self.assertEqual(self.s.req("POST", "/ticks", {"at": 50}, token="op", key="t")[0], 200)
        r = self.s.req("POST", "/couriers/c1/reports", {"event": "delivered", "order_id": "x", "at": 900},
                       token="k1", key="r")
        self.assertEqual(r[0], 409)
        self.assertEqual(self.s.req("GET", "/summary", token="op")[1]["at"], 50)
        self.assertEqual(self.s.req("POST", "/ticks", {"at": 60}, token="op", key="t2")[0], 200)


class Queries(Base):
    def test_query_422(self):  # §6, §9: every read refusal is 422 validation_failed, never 500
        self.order(key="k")
        for path in ("/orders?after=nope", "/orders?after=", "/orders?limit=0", "/orders?limit=201",
                     "/orders?limit=x", "/orders?status=idle", "/ledger?after=nope", "/ledger?after=o000001",
                     "/ledger?limit=0", "/ledger?limit=201"):
            with self.subTest(path=path):
                r = self.s.req("GET", path, token="op")
                self.assertEqual((r[0], code(r)), (422, "validation_failed"))
        for path in ("/orders?limit=1", "/orders?limit=200", "/orders?status=placed", "/orders?after=o000001",
                     "/ledger?limit=200", "/orders?unknown=1"):
            with self.subTest(path=path):
                self.assertEqual(self.s.req("GET", path, token="op")[0], 200)


class Stage2Reads(Base):
    """Capacity at reset, GET /couriers, as_of (checked after the path id; R11)."""

    def test_capacity_reset(self):
        for bad in (0, 5, True, 1.5, "2", None):
            body = copy.deepcopy(RESET)
            body["couriers"][0]["capacity"] = bad
            r = self.s.req("POST", "/_test/reset", body)
            self.assertEqual((r[0], code(r)), (422, "validation_failed"), bad)
        body = copy.deepcopy(RESET)
        body["couriers"][0]["capacity"] = 3
        self.assertEqual(self.s.req("POST", "/_test/reset", body)[0], 204)
        self.assertEqual(self.s.req("GET", "/couriers/c1", token="op")[1]["capacity"], 3)
        self.assertEqual(self.s.req("GET", "/couriers/c2", token="op")[1]["capacity"], 1)

    def test_list_couriers(self):
        body = copy.deepcopy(RESET)
        body["couriers"] = [{"courier_id": cid, "location": {"x": 1, "y": 1}, "token": "k" + cid}
                            for cid in ("c10", "c2", "C1", "c1")]
        self.assertEqual(self.s.req("POST", "/_test/reset", body)[0], 204)
        st, doc = self.s.req("GET", "/couriers", token="op")
        self.assertEqual(st, 200)
        self.assertEqual(list(doc), ["couriers"])
        self.assertEqual([c["courier_id"] for c in doc["couriers"]], ["C1", "c1", "c10", "c2"])
        for c in doc["couriers"]:
            self.assertEqual(self.s.req("GET", "/couriers/" + c["courier_id"], token="op")[1], c)
        for tok in ("t1", "kc1"):
            self.assertEqual(self.s.req("GET", "/couriers", token=tok)[0], 403)
        self.assertEqual(self.s.req("GET", "/couriers")[0], 401)

    def test_as_of_check_order(self):
        o = self.order(at=100)[1]["order"]
        oid = o["order_id"]
        self.assertEqual(self.s.req("POST", "/ticks", {"at": 500}, token="op", key="t")[0], 200)
        # path id first: unknown order or another customer's order is 404 even with a bad as_of
        for tok, path in (("op", "/orders/nope?as_of=x"), ("t2", f"/orders/{oid}?as_of=x"),
                          ("t1", "/orders/nope?as_of=99999")):
            r = self.s.req("GET", path, token=tok)
            self.assertEqual((r[0], code(r)), (404, "not_found"), path)
        for bad in ("x", "", "-1", "501", "1.0", "+1", "%201"):
            for path in (f"/orders/{oid}?as_of={bad}", f"/summary?as_of={bad}"):
                r = self.s.req("GET", path, token="op")
                self.assertEqual((r[0], code(r)), (422, "validation_failed"), path)
        r = self.s.req("GET", f"/orders/{oid}?as_of=1&as_of=2", token="op")
        self.assertEqual(r[0], 422)
        # placed after as_of → 404; at/after placement → 200 (customer may use as_of too, R11)
        r = self.s.req("GET", f"/orders/{oid}?as_of=99", token="op")
        self.assertEqual((r[0], code(r)), (404, "not_found"))
        self.assertEqual(self.s.req("GET", f"/orders/{oid}?as_of=100", token="t1")[0], 200)
        past, now = self.s.req("GET", f"/orders/{oid}?as_of=500", token="op"), self.s.req("GET", f"/orders/{oid}",
                                                                                          token="op")
        self.assertEqual(past[0], 200)
        self.assertIsNone(past[1]["eta"])  # stage 3: eta is null in a read of the past
        self.assertEqual({k: v for k, v in past[1].items() if k != "eta"},
                         {k: v for k, v in now[1].items() if k != "eta"})
        self.assertEqual(self.s.req("GET", "/summary?as_of=500", token="op"),
                         self.s.req("GET", "/summary", token="op"))
        self.assertEqual(self.s.req("GET", "/summary?as_of=0", token="op")[1]["at"], 0)


class Stage4Cancel(Base):
    """Cancellations: customer only, another customer's order 404 (path step), {"at"} body, §10 key, stale_time."""

    def placed_order(self, at=100, key="sched", token="t1"):
        # scheduled far ahead: not dispatched now (an order is not dispatched earlier than 1,800 s before ready_at)
        st, r = self.s.req("POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 30, "y": 18}, "price": 8400,
                                               "at": at, "scheduled_for": at + 20000}, token=token, key=key)
        self.assertEqual(st, 201, r)
        self.assertEqual(r["order"]["status"], "placed")
        return r["order"]["order_id"]

    def test_check_order_and_effect(self):
        oid = self.placed_order()
        path = f"/orders/{oid}/cancel"
        self.assertEqual(self.s.req("POST", path, {"at": 200}, key="c")[0], 401)
        for tok in ("op", "k1"):
            r = self.s.req("POST", path, raw=b"{", token=tok, key="c")
            self.assertEqual((r[0], code(r)), (403, "forbidden"))
        for tok, p in (("t2", path), ("t1", "/orders/nope/cancel")):  # another customer's / unknown: 404 before body
            r = self.s.req("POST", p, raw=b"{", token=tok, key="c")
            self.assertEqual((r[0], code(r)), (404, "not_found"))
        for bad in ({}, {"at": -1}, {"at": 1.5}, {"at": 200, "x": 1}, []):
            r = self.s.req("POST", path, bad, token="t1", key="c-bad")
            self.assertEqual((r[0], code(r)), (422, "validation_failed"), bad)
        r = self.s.req("POST", path, {"at": 200}, token="t1")  # no Idempotency-Key
        self.assertEqual((r[0], code(r)), (422, "validation_failed"))
        r = self.s.req("POST", path, {"at": 50}, token="t1", key="c-stale")
        self.assertEqual((r[0], code(r)), (409, "stale_time"))
        first = self.s.req("POST", path, {"at": 200}, token="t1", key="c")
        self.assertEqual(first[0], 200, first)
        self.assertEqual(set(first[1]), {"order", "dispatches", "routes"})
        self.assertEqual((first[1]["order"]["status"], first[1]["order"]["cancelled_at"]), ("cancelled", 200))
        self.assertEqual(self.s.req("POST", path, {"at": 200}, token="t1", key="c"), first)  # §10 replay
        r = self.s.req("POST", path, {"at": 300}, token="t1", key="c")
        self.assertEqual(code(r), "idempotency_key_reuse")
        r = self.s.req("POST", path, {"at": 300}, token="t1", key="c2")
        self.assertEqual((r[0], code(r)), (409, "too_late"))
        self.assertEqual(self.s.req("GET", f"/orders/{oid}", token="t1")[1]["status"], "cancelled")
        listed = self.s.req("GET", "/orders?status=cancelled", token="op")[1]["orders"]
        self.assertEqual([o["order_id"] for o in listed], [oid])
        self.assertEqual(self.s.req("GET", "/summary", token="op")[1]["cancelled"], 1)

    def test_cancel_survives_restart(self):
        oid = self.placed_order()
        first = self.s.req("POST", f"/orders/{oid}/cancel", {"at": 200}, token="t1", key="c")
        self.s.restart()
        self.assertEqual(self.s.req("POST", f"/orders/{oid}/cancel", {"at": 200}, token="t1", key="c"), first)
        self.assertEqual(self.s.req("GET", f"/orders/{oid}", token="op")[1]["status"], "cancelled")


class Idempotency(Base):
    def test_replay_changes_nothing(self):
        a = self.order(key="k")
        b = self.order(key="k")
        self.assertEqual(a, b)
        self.assertEqual(len(self.s.req("GET", "/orders", token="op")[1]["orders"]), 1)

    def test_reuse(self):
        self.order(key="k")
        r = self.order(key="k", price=9000)
        self.assertEqual((r[0], code(r)), (409, "idempotency_key_reuse"))
        # same key on another path (same caller: ops on /ticks twice is the same path; use the customer key on ticks
        # is a 403, so check path via ops)
        self.assertEqual(self.s.req("POST", "/ticks", {"at": 200}, token="op", key="z")[0], 200)
        r = self.s.req("POST", "/ticks", {"at": 201}, token="op", key="z")
        self.assertEqual(code(r), "idempotency_key_reuse")

    def test_body_equality_is_parsed_json(self):  # R3
        a = self.s.req("POST", "/ticks", raw=b'{"at": 7}', token="op", key="z")
        b = self.s.req("POST", "/ticks", raw=b'{ "at":7 }', token="op", key="z")
        self.assertEqual(a, b)

    def test_scoped_to_caller(self):
        a = self.order(key="same", token="t1")
        b = self.order(key="same", token="t2")
        self.assertEqual((a[0], b[0]), (201, 201))
        self.assertNotEqual(a[1]["order"]["order_id"], b[1]["order"]["order_id"])

    def test_refusal_is_replayed(self):  # R4
        self.assertEqual(self.s.req("POST", "/ticks", {"at": 500}, token="op", key="t")[0], 200)
        r1 = self.order(at=10, key="s")
        self.assertEqual(code(r1), "stale_time")
        self.assertEqual(self.order(at=10, key="s"), r1)
        w = self.s.req("POST", "/couriers/c1/reports", {"event": "picked_up", "order_id": "x", "at": 600},
                       token="k1", key="w")
        self.assertEqual(code(w), "wrong_order")
        self.assertEqual(self.s.req("POST", "/couriers/c1/reports", {"event": "picked_up", "order_id": "x",
                                                                      "at": 600}, token="k1", key="w"), w)


class Transfer(Base):
    def test_round_trip(self):
        o = self.order(key="k")
        self.s.req("POST", "/ticks", {"at": 300}, token="op", key="t")
        st, doc = self.s.req("GET", "/_test/export")
        self.assertEqual(st, 200)
        self.assertEqual((doc["format"], doc["version"]), ("dispatch-export", 4))
        before = {p: self.s.req("GET", p, token="op") for p in ("/orders", "/ledger", "/summary", "/couriers/c1")}
        self.assertEqual(self.s.req("POST", "/_test/reset", RESET)[0], 204)
        self.assertEqual(self.s.req("POST", "/_test/import", doc)[0], 204)
        for p, v in before.items():
            self.assertEqual(self.s.req("GET", p, token="op"), v)
        self.assertEqual(self.order(key="k"), o)  # completed responses travel
        r = self.order(at=10, key="new")
        self.assertEqual(code(r), "stale_time")  # highest at travels
        # survives a restart too
        self.s.restart()
        self.assertEqual(self.order(key="k"), o)

    def test_foreign_documents(self):
        self.order(key="k")
        _, doc = self.s.req("GET", "/_test/export")
        before = self.s.req("GET", "/orders", token="op")
        tampered = copy.deepcopy(doc)
        tampered["state"]["max_at"] = 0
        wrong_ver = copy.deepcopy(doc)
        wrong_ver["version"] = 5
        relabelled = copy.deepcopy(doc)
        relabelled["version"] = 1  # a v2 document passed off as a stage-1 one
        extra = copy.deepcopy(doc)
        extra["x"] = 1
        for bad in (tampered, wrong_ver, relabelled, extra, {}, [], {"restaurants": []}, "x", None):
            with self.subTest(bad=str(bad)[:40]):
                r = self.s.req("POST", "/_test/import", bad, raw=None if bad is not None else b"nope")
                self.assertEqual((r[0], code(r)), (422, "validation_failed"))
        self.assertEqual(self.s.req("GET", "/orders", token="op"), before)


class Durability(Base):
    def test_restart_keeps_every_response(self):
        o = self.order(key="k")
        oid = o[1]["order"]["order_id"]
        t = self.s.req("POST", "/ticks", {"at": 400}, token="op", key="t")
        before = {p: self.s.req("GET", p, token="op") for p in ("/orders", "/summary", "/couriers/c1", "/ledger")}
        self.s.restart()
        self.assertEqual(self.s.req("GET", "/health")[0], 200)
        for p, v in before.items():
            self.assertEqual(self.s.req("GET", p, token="op"), v)
        self.assertEqual(self.order(key="k"), o)
        self.assertEqual(self.s.req("POST", "/ticks", {"at": 400}, token="op", key="t"), t)
        self.assertEqual(code(self.s.req("POST", "/ticks", {"at": 399}, token="op", key="t3")), "stale_time")
        self.assertEqual(self.s.req("GET", "/orders/" + oid, token="t1")[0], 200)

    def test_torn_last_line_dropped(self):
        self.order(key="k")
        with open(os.path.join(self.s.dir, "journal.jsonl"), "ab") as f:
            f.write(b'{"delta": {"orders"')
        self.s.restart()
        self.assertEqual(len(self.s.req("GET", "/orders", token="op")[1]["orders"]), 1)
        self.assertEqual(self.order(at=200, key="k2")[0], 201)  # appends after the cut point
        self.s.restart()
        self.assertEqual(len(self.s.req("GET", "/orders", token="op")[1]["orders"]), 2)

    def test_journal_of_old_epoch_ignored(self):
        self.order(key="k")
        jp = os.path.join(self.s.dir, "journal.jsonl")
        old = open(jp, "rb").read()
        self.assertEqual(self.s.req("POST", "/_test/reset", RESET)[0], 204)
        with open(jp, "wb") as f:  # crash between the snapshot rename and the journal rename
            f.write(old)
        self.s.restart()
        self.assertEqual(self.s.req("GET", "/orders", token="op")[1]["orders"], [])

    def test_reset_survives_restart(self):
        self.s.restart()
        self.assertEqual(self.s.req("GET", "/couriers/c1", token="k1")[0], 200)


if __name__ == "__main__":
    unittest.main()
