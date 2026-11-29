"""Tester library: HTTP client, invariant monitor, world builders. Stdlib only."""
import http.client, json, time, threading, itertools, urllib.parse, os

class Fail(AssertionError):
    pass
class Skip(Exception):
    pass

def check(cond, msg="check failed"):
    if not cond:
        raise Fail(msg)

def eq(actual, expected, what=""):
    if actual != expected:
        raise Fail("%s: expected %r, got %r" % (what, expected, actual))

class R:
    def __init__(self, status, raw, dt, headers):
        self.status, self.raw, self.dt, self.headers = status, raw, dt, headers
        try:
            self.body = json.loads(raw) if raw else None
        except Exception:
            self.body = None
    def __repr__(self):
        return "%s %s" % (self.status, self.raw[:300])
    @property
    def code(self):
        b = self.body
        return b["error"]["code"] if isinstance(b, dict) and isinstance(b.get("error"), dict) else None

ERR_CODES = {"unauthenticated", "forbidden", "not_found", "validation_failed", "stale_time", "no_capacity",
             "wrong_order", "wrong_state", "not_ready", "idempotency_key_reuse"}
ORDER_KEYS = {"order_id", "customer_id", "restaurant_id", "dropoff", "price", "status", "placed_at", "ready_at",
              "promised_by", "courier_id", "dispatched_at", "picked_up_at", "delivered_at"}
COURIER_KEYS = {"courier_id", "status", "location", "order_id", "delivered_count"}
LEDGER_KEYS = {"order_id", "courier_id", "restaurant_id", "price", "restaurant", "courier", "platform"}
SUMMARY_KEYS = {"at", "accepted", "delivered", "value", "restaurant_total", "courier_total", "platform_total"}

def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)

def travel(a, b):
    return 20 * (abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]))

def split(price, rloc, dloc):
    rest = price * 70 // 100
    blocks = abs(rloc["x"] - dloc["x"]) + abs(rloc["y"] - dloc["y"])
    cour = min(600 + 10 * blocks, price - rest)
    return rest, cour, price - rest - cour

def order_value(o):
    p = o["price"]
    late = o["delivered_at"] - o["promised_by"]
    if late <= 0: return p
    if late <= 1800: return p * (1800 - late) // 1800
    return -(p // 2)


class Monitor:
    """Asserts every invariant stated over all responses on every response seen (serial driver)."""
    def __init__(self):
        self.reset_model()
        self.paused = False
        self.seen = 0
    def reset_model(self):
        self.known = True
        self.couriers = {}   # id -> [status, order_id]
        self.orders = {}     # id -> dict(status, promised_by)
    def disable(self):
        self.known = False

    def observe(self, method, path, req, resp):
        self.seen += 1
        if resp.dt > (10.0 if path.startswith("/_test/") else 1.0):
            raise Fail("%s %s took %.2fs, limit 1 s (10 s for reset/import)" % (method, path, resp.dt))
        if resp.status >= 400:
            b = resp.body
            if not (isinstance(b, dict) and set(b) == {"error"} and isinstance(b["error"], dict)
                    and set(b["error"]) == {"code", "message"} and isinstance(b["error"]["code"], str)
                    and isinstance(b["error"]["message"], str)):
                raise Fail("%s %s: error body must be {\"error\":{\"code\",\"message\"}} (§4), got %r" % (method, path, resp.raw[:200]))
            if b["error"]["code"] not in ERR_CODES:
                raise Fail("%s %s: unknown error code %r" % (method, path, b["error"]["code"]))
            return
        if path == "/_test/reset" and resp.status == 204:
            self.reset_model(); return
        if path == "/_test/import" and resp.status == 204:
            self.disable(); return
        if method != "POST":
            self._read(method, path, resp); return
        if path == "/orders" and resp.status == 201:
            b = resp.body
            if not (isinstance(b, dict) and set(b) == {"order", "dispatches"}):
                raise Fail("POST /orders 201 body must be exactly {order, dispatches} (§6), got %r" % resp.raw[:200])
            self.check_order_obj(b["order"], "POST /orders")
            if self.paused: return
            self.orders[b["order"]["order_id"]] = {"status": "placed", "promised_by": b["order"]["promised_by"]}
            self._dispatches(b["dispatches"], req.get("at"), b["order"], None)
        elif path.startswith("/couriers/") and path.endswith("/reports") and resp.status == 200:
            b = resp.body
            if not (isinstance(b, dict) and set(b) == {"courier", "dispatches"}):
                raise Fail("report 200 body must be exactly {courier, dispatches} (§7), got %r" % resp.raw[:200])
            self.check_courier_obj(b["courier"], "report")
            if self.paused: return
            cid = path.split("/")[2]
            c = self.couriers.get(cid)
            if c is not None and self.known:
                if req.get("event") == "picked_up":
                    c[0] = "to_dropoff"; self.orders[req["order_id"]]["status"] = "picked_up"
                elif req.get("event") == "delivered":
                    self.orders[req["order_id"]]["status"] = "delivered"; c[0] = "idle"; c[1] = None
            self._dispatches(b["dispatches"], req.get("at"), None, b["courier"])
        elif path == "/ticks" and resp.status == 200:
            b = resp.body
            if not (isinstance(b, dict) and set(b) == {"dispatches"}):
                raise Fail("tick 200 body must be exactly {dispatches} (§8), got %r" % resp.raw[:200])
            if self.paused: return
            self._dispatches(b["dispatches"], req.get("at"), None, None)

    def _read(self, method, path, resp):
        b = resp.body
        if path.startswith("/orders/") and resp.status == 200:
            self.check_order_obj(b, "GET " + path)
        elif path.startswith("/couriers/") and resp.status == 200:
            self.check_courier_obj(b, "GET " + path)

    def check_order_obj(self, o, where):
        if not (isinstance(o, dict) and set(o) == ORDER_KEYS):
            raise Fail("%s: order must have exactly the §6 fields, got %r" % (where, o))
        if o["status"] not in ("placed", "dispatched", "picked_up", "delivered"):
            raise Fail("%s: bad order status %r" % (where, o["status"]))
        for k in ("price", "placed_at", "ready_at", "promised_by"):
            if not is_int(o[k]): raise Fail("%s: %s must be an integer, got %r" % (where, k, o[k]))
        for k in ("courier_id", "dispatched_at", "picked_up_at", "delivered_at"):
            pass
        if o["status"] == "placed":
            if not (o["courier_id"] is None and o["dispatched_at"] is None and o["picked_up_at"] is None and o["delivered_at"] is None):
                raise Fail("%s: placed order carries dispatch fields: %r" % (where, o))
        else:
            if not (isinstance(o["courier_id"], str) and is_int(o["dispatched_at"])):
                raise Fail("%s: %s order needs courier_id and dispatched_at: %r" % (where, o["status"], o))

    def check_courier_obj(self, c, where):
        if not (isinstance(c, dict) and set(c) == COURIER_KEYS):
            raise Fail("%s: courier must have exactly the §7 fields, got %r" % (where, c))
        if c["status"] not in ("idle", "to_pickup", "to_dropoff"):
            raise Fail("%s: bad courier status %r" % (where, c["status"]))
        if (c["status"] == "idle") != (c["order_id"] is None):
            raise Fail("%s: order_id must be null exactly when idle: %r" % (where, c))
        loc = c["location"]
        if not (isinstance(loc, dict) and set(loc) == {"x", "y"} and is_int(loc["x"]) and is_int(loc["y"])):
            raise Fail("%s: bad location %r" % (where, loc))
        if not is_int(c["delivered_count"]): raise Fail("%s: delivered_count must be int" % where)

    def _dispatches(self, ds, at, placed_order, courier_obj):
        if not isinstance(ds, list): raise Fail("dispatches must be an array")
        seen_c, seen_o = set(), set()
        for d in ds:
            if not (isinstance(d, dict) and set(d) == {"courier_id", "order_id"}):
                raise Fail("a dispatch is exactly {courier_id, order_id} (§8), got %r" % (d,))
            if d["courier_id"] in seen_c or d["order_id"] in seen_o:
                raise Fail("§8: one response never names a courier or an order twice: %r" % (ds,))
            seen_c.add(d["courier_id"]); seen_o.add(d["order_id"])
            if not self.known: continue
            c = self.couriers.get(d["courier_id"])
            o = self.orders.get(d["order_id"])
            if c is None or o is None:
                raise Fail("dispatch names an unknown courier/order: %r" % (d,))
            if c[0] != "idle":
                raise Fail("§1.3/§1.2: dispatch to a courier who is not idle (%s): %r" % (c[0], d))
            if o["status"] != "placed":
                raise Fail("§1.1/§1.3: dispatch of an order already %s: %r" % (o["status"], d))
            c[0] = "to_pickup"; c[1] = d["order_id"]; o["status"] = "dispatched"
        if placed_order is not None:
            mine = [d for d in ds if d["order_id"] == placed_order["order_id"]]
            if mine and placed_order["status"] != "dispatched":
                raise Fail("§6: response dispatches the order, so it must show 'dispatched': %r" % (placed_order,))
            if not mine and placed_order["status"] != "placed":
                raise Fail("§6: order not dispatched by this response must be 'placed': %r" % (placed_order,))
            if mine and not (placed_order["courier_id"] == mine[0]["courier_id"] and placed_order["dispatched_at"] == at):
                raise Fail("§8: dispatched order must carry courier_id and dispatched_at = at: %r" % (placed_order,))
        if courier_obj is not None:
            mine = [d for d in ds if d["courier_id"] == courier_obj["courier_id"]]
            if mine and not (courier_obj["status"] == "to_pickup" and courier_obj["order_id"] == mine[0]["order_id"]):
                raise Fail("§7: courier must be shown as this response's own dispatches leave it: %r vs %r" % (courier_obj, mine))
            if not mine and courier_obj["status"] == "to_pickup":
                raise Fail("§7: courier shown to_pickup with no dispatch in this response: %r" % (courier_obj,))
        # §1.4
        if self.known and is_int(at):
            idle = [k for k, v in self.couriers.items() if v[0] == "idle"]
            if idle:
                for oid, o in self.orders.items():
                    if o["status"] == "placed" and o["promised_by"] < at:
                        raise Fail("§1.4: response at=%d leaves courier(s) %s idle while order %s is undispatched past promised_by=%d"
                                   % (at, idle[:3], oid, o["promised_by"]))


class Svc:
    def __init__(self, base):
        u = urllib.parse.urlparse(base)
        self.host, self.port = u.hostname, u.port or 80
        self.mon = Monitor()
        self.n = itertools.count(1)
        self.tag = "k%d-" % (os.getpid() % 100000)
        self.world = None
        self.seen_keys = {}
        self.lock = threading.Lock()

    def key(self):
        return "%s%d" % (self.tag, next(self.n))

    def call(self, method, path, token=None, body=None, key=None, raw=None, headers=None, monitor=True, timeout=12):
        h = {}
        if token is not None: h["Authorization"] = "Bearer " + token
        if key is not None: h["Idempotency-Key"] = key
        data = None
        if raw is not None:
            data = raw if isinstance(raw, bytes) else raw.encode()
        elif body is not None:
            data = json.dumps(body).encode()
        if data is not None: h["Content-Type"] = "application/json"
        if headers: h.update(headers)
        t0 = time.perf_counter()
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            conn.request(method, path, body=data, headers=h)
            r = conn.getresponse()
            raw_b = r.read()
            dt = time.perf_counter() - t0
            resp = R(r.status, raw_b, dt, dict(r.getheaders()))
        finally:
            conn.close()
        if monitor:
            req = body if isinstance(body, dict) else {}
            if not req and raw is not None:
                try: req = json.loads(raw)
                except Exception: req = {}
                if not isinstance(req, dict): req = {}
            with self.lock:
                rk = (token, key, path)
                replay = False
                if key is not None and resp.status in (200, 201):
                    if self.seen_keys.get(rk) == resp.raw:
                        replay = True        # a replayed response: the model already applied it
                    else:
                        self.seen_keys[rk] = resp.raw
                if replay:
                    was, self.mon.paused = self.mon.paused, True
                    try: self.mon.observe(method, path, req, resp)
                    finally: self.mon.paused = was
                else:
                    self.mon.observe(method, path, req, resp)
        return resp

    # ---- world
    def reset(self, world=None):
        w = world or std_world()
        r = self.call("POST", "/_test/reset", body=w)
        eq(r.status, 204, "POST /_test/reset")
        self.world = w
        self.seen_keys = {}
        self.mon.couriers = {c["courier_id"]: ["idle", None] for c in w["couriers"]}
        return w

    def ops(self, method, path, body=None, **kw):
        return self.call(method, path, token=self.world["ops_token"], body=body, **kw)

    def cust(self, cid, method, path, body=None, **kw):
        tok = [c["token"] for c in self.world["customers"] if c["customer_id"] == cid][0]
        return self.call(method, path, token=tok, body=body, **kw)

    def cour(self, cid, method, path, body=None, **kw):
        tok = [c["token"] for c in self.world["couriers"] if c["courier_id"] == cid][0]
        return self.call(method, path, token=tok, body=body, **kw)

    def order(self, cust, rid, dropoff, price, at, key=None, **kw):
        return self.cust(cust, "POST", "/orders", {"restaurant_id": rid, "dropoff": dropoff, "price": price, "at": at},
                         key=key or self.key(), **kw)

    def place(self, cust, rid, dropoff, price, at):
        """Place an order that any sane policy accepts; returns (order, dispatches)."""
        r = self.order(cust, rid, dropoff, price, at)
        eq(r.status, 201, "easy order should be accepted (%r)" % r)
        return r.body["order"], r.body["dispatches"]

    def tick(self, at, key=None, **kw):
        return self.ops("POST", "/ticks", {"at": at}, key=key or self.key(), **kw)

    def report(self, cid, event, oid, at, key=None, **kw):
        return self.cour(cid, "POST", "/couriers/%s/reports" % cid, {"event": event, "order_id": oid, "at": at},
                         key=key or self.key(), **kw)

    def get_order(self, oid):
        r = self.ops("GET", "/orders/" + oid); eq(r.status, 200, "GET order"); return r.body
    def get_courier(self, cid):
        r = self.ops("GET", "/couriers/" + cid); eq(r.status, 200, "GET courier"); return r.body
    def summary(self):
        r = self.ops("GET", "/summary"); eq(r.status, 200, "GET /summary"); return r.body
    def all_orders(self):
        out, after = [], None
        while True:
            q = "/orders?limit=200" + ("&after=" + after if after else "")
            r = self.ops("GET", q); eq(r.status, 200, "GET /orders")
            out += r.body["orders"]
            if not r.body["has_more"]: return out
            after = r.body["orders"][-1]["order_id"]
    def all_ledger(self):
        out, after = [], None
        while True:
            q = "/ledger?limit=200" + ("&after=" + after if after else "")
            r = self.ops("GET", q); eq(r.status, 200, "GET /ledger")
            out += r.body["entries"]
            if not r.body["has_more"]: return out
            after = r.body["entries"][-1]["order_id"]

    def dispatch_order(self, oid, start_at):
        """Tick (every 60 s) until the order is dispatched; returns (order, at). Guard guarantees dispatch by promised_by+1 if a courier is idle."""
        o = self.get_order(oid); at = start_at
        n = 0
        while o["status"] == "placed":
            at += 60
            self.tick(at); n += 1
            o = self.get_order(oid)
            check(n < 2000, "order %s never dispatched" % oid)
        return o, max(at, o["dispatched_at"])

    def run_order(self, o, at, deliver_at=None):
        """Drive one dispatched order through picked_up and delivered. Returns (picked_resp, delivered_resp, delivered_at)."""
        o = self.get_order(o["order_id"])
        cid = o["courier_id"]
        at = max(at, o["ready_at"])
        p = self.report(cid, "picked_up", o["order_id"], at); eq(p.status, 200, "picked_up report %r" % p)
        da = deliver_at if deliver_at is not None else at + 20
        d = self.report(cid, "delivered", o["order_id"], da); eq(d.status, 200, "delivered report %r" % d)
        return p, d, da

def std_world():
    return {
        "restaurants": [
            {"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600},
            {"restaurant_id": "r2", "location": {"x": 200, "y": 100}, "prep_seconds": 300},
            {"restaurant_id": "r3", "location": {"x": 0, "y": 0}, "prep_seconds": 120},
        ],
        "couriers": [
            {"courier_id": "c1", "location": {"x": 3, "y": 40}, "token": "tc1"},
            {"courier_id": "c2", "location": {"x": 12, "y": 14}, "token": "tc2"},
            {"courier_id": "c3", "location": {"x": 390, "y": 390}, "token": "tc3"},
        ],
        "customers": [{"customer_id": "u1", "token": "tu1"}, {"customer_id": "u2", "token": "tu2"}],
        "ops_token": "tops",
    }

def solo_world(cloc=(10, 12), prep=600, rloc=(10, 12)):
    """One courier, one restaurant, one customer: lets a test control who gets the order."""
    return {
        "restaurants": [{"restaurant_id": "r1", "location": {"x": rloc[0], "y": rloc[1]}, "prep_seconds": prep}],
        "couriers": [{"courier_id": "c1", "location": {"x": cloc[0], "y": cloc[1]}, "token": "tc1"}],
        "customers": [{"customer_id": "u1", "token": "tu1"}, {"customer_id": "u2", "token": "tu2"}],
        "ops_token": "tops",
    }

def far_world():
    """The only courier is ~16,000 s from the only restaurant: any order is undeliverable in time -> a sane service refuses."""
    return {
        "restaurants": [{"restaurant_id": "r1", "location": {"x": 0, "y": 0}, "prep_seconds": 60}],
        "couriers": [{"courier_id": "c1", "location": {"x": 399, "y": 399}, "token": "tc1"}],
        "customers": [{"customer_id": "u1", "token": "tu1"}],
        "ops_token": "tops",
    }

def wide_world(n=60):
    w = std_world()
    w["couriers"] = [{"courier_id": "c%03d" % i, "location": {"x": 10 + i % 5, "y": 12 + i % 7}, "token": "tc%03d" % i} for i in range(n)]
    return w
