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
              "promised_by", "courier_id", "dispatched_at", "picked_up_at", "delivered_at", "scheduled_for", "eta"}
COURIER_KEYS = {"courier_id", "status", "location", "order_id", "delivered_count", "capacity", "order_ids", "route", "shift"}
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
    """Asserts every invariant stated over all responses on every response seen (serial driver). Stage 2 model:
    per courier capacity, held orders (dispatch order), route; per order status/promised_by/locations."""
    def __init__(self):
        self.reset_model()
        self.paused = False
        self.seen = 0
    def reset_model(self):
        self.known = True
        self.dirty = False
        self.couriers = {}   # id -> dict(cap, held[list], route[list of (oid, action)], loc)
        self.orders = {}     # id -> dict(status, promised_by, rest_loc, drop, courier)
        self.rests = {}
        self.max_at = 0
    def disable(self):
        self.known = False
    def seed(self, world):
        self.reset_model()
        self.rests = {r["restaurant_id"]: (r["location"]["x"], r["location"]["y"]) for r in world["restaurants"]}
        self.couriers = {c["courier_id"]: {"cap": c.get("capacity", 1), "held": [], "route": [], "shift": c.get("shift"),
                                            "loc": (c["location"]["x"], c["location"]["y"])} for c in world["couriers"]}
    @property
    def live(self):
        return self.known and not self.dirty and not self.paused

    def observe(self, method, path, req, resp, replay=False):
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
            return   # Svc.reset seeds the model with the world
        if path == "/_test/import" and resp.status == 204:
            self.disable(); return
        if method != "POST":
            self._read(method, path, resp); return
        p = path.split("?")[0]
        b = resp.body
        if p == "/orders" and resp.status == 201:
            if not (isinstance(b, dict) and set(b) == {"order", "dispatches", "routes"}):
                raise Fail("POST /orders 201 body must be exactly {order, dispatches, routes} (Routes), got %r" % resp.raw[:200])
            self.check_order_obj(b["order"], "POST /orders")
            self._struct(b["dispatches"], b["routes"])
            if replay: return
            if not self.live:
                if self.paused: self.dirty = True
                return
            o = b["order"]
            self.orders[o["order_id"]] = {"status": "placed", "promised_by": o["promised_by"], "rest": o["restaurant_id"],
                                          "drop": (o["dropoff"]["x"], o["dropoff"]["y"]), "courier": None}
            self._apply(b["dispatches"], b["routes"], req.get("at"), None, None, o, None)
        elif p.startswith("/couriers/") and p.endswith("/reports") and resp.status == 200:
            if not (isinstance(b, dict) and set(b) == {"courier", "dispatches", "routes"}):
                raise Fail("report 200 body must be exactly {courier, dispatches, routes} (Reports), got %r" % resp.raw[:200])
            self.check_courier_obj(b["courier"], "report")
            self._struct(b["dispatches"], b["routes"])
            if replay: return
            if not self.live:
                if self.paused: self.dirty = True
                return
            cid = p.split("/")[2]
            self._apply(b["dispatches"], b["routes"], req.get("at"), cid, (req.get("event"), req.get("order_id")), None, b["courier"])
        elif p == "/ticks" and resp.status == 200:
            if not (isinstance(b, dict) and set(b) == {"dispatches", "routes"}):
                raise Fail("tick 200 body must be exactly {dispatches, routes} (Routes), got %r" % resp.raw[:200])
            self._struct(b["dispatches"], b["routes"])
            if replay: return
            if not self.live:
                if self.paused: self.dirty = True
                return
            self._apply(b["dispatches"], b["routes"], req.get("at"), None, None, None, None)

    def _read(self, method, path, resp):
        b = resp.body
        p = path.split("?")[0]
        if p.startswith("/orders/") and resp.status == 200 and "as_of" not in path:
            self.check_order_obj(b, "GET " + path)
        elif p == "/couriers" and resp.status == 200:
            if not (isinstance(b, dict) and set(b) == {"couriers"} and isinstance(b["couriers"], list)):
                raise Fail("GET /couriers must be {couriers: [...]}, got %r" % resp.raw[:200])
            ids = [c.get("courier_id") for c in b["couriers"]]
            if ids != sorted(ids): raise Fail("GET /couriers must be in courier_id order, got %r" % ids[:6])
            for c in b["couriers"]:
                self.check_courier_obj(c, "GET /couriers"); self._vs_model(c)
        elif p.startswith("/couriers/") and resp.status == 200:
            self.check_courier_obj(b, "GET " + path); self._vs_model(b)

    def _vs_model(self, c):
        if not self.live: return
        m = self.couriers.get(c["courier_id"])
        if m is None: return
        want_route = [{"order_id": o, "action": a} for o, a in m["route"]]
        if c["route"] != want_route:
            raise Fail("courier %s route %r differs from the routes the responses gave: %r" % (c["courier_id"], c["route"], want_route))
        if c["order_ids"] != m["held"]:
            raise Fail("courier %s order_ids %r != orders dispatched to it in dispatch order %r" % (c["courier_id"], c["order_ids"], m["held"]))
        if c["capacity"] != m["cap"]:
            raise Fail("courier %s capacity %r != %r" % (c["courier_id"], c["capacity"], m["cap"]))
        if c["shift"] != m["shift"]:
            raise Fail("courier %s shift %r != the reset's %r" % (c["courier_id"], c["shift"], m["shift"]))
        if (c["location"]["x"], c["location"]["y"]) != m["loc"]:
            raise Fail("courier %s location %r != stop of its last report %r" % (c["courier_id"], c["location"], m["loc"]))

    def check_order_obj(self, o, where):
        if not (isinstance(o, dict) and set(o) == ORDER_KEYS):
            raise Fail("%s: order must have exactly the §6 fields, got %r" % (where, o))
        if o["status"] not in ("placed", "dispatched", "picked_up", "delivered"):
            raise Fail("%s: bad order status %r" % (where, o["status"]))
        for k in ("price", "placed_at", "ready_at", "promised_by"):
            if not is_int(o[k]): raise Fail("%s: %s must be an integer, got %r" % (where, k, o[k]))
        if not (o["scheduled_for"] is None or is_int(o["scheduled_for"])): raise Fail("%s: scheduled_for must be null or an integer: %r" % (where, o["scheduled_for"]))
        if o["status"] in ("dispatched", "picked_up"):
            if not is_int(o["eta"]): raise Fail("%s: eta of a %s order must be an integer, got %r" % (where, o["status"], o["eta"]))
        elif o["eta"] is not None:
            raise Fail("%s: eta of a %s order must be null, got %r" % (where, o["status"], o["eta"]))
        if o["status"] == "placed":
            if not (o["courier_id"] is None and o["dispatched_at"] is None and o["picked_up_at"] is None and o["delivered_at"] is None):
                raise Fail("%s: placed order carries dispatch fields: %r" % (where, o))
        else:
            if not (isinstance(o["courier_id"], str) and is_int(o["dispatched_at"])):
                raise Fail("%s: %s order needs courier_id and dispatched_at: %r" % (where, o["status"], o))

    def check_courier_obj(self, c, where):
        if not (isinstance(c, dict) and set(c) == COURIER_KEYS):
            raise Fail("%s: courier must have exactly the stage-2 record fields, got %r" % (where, c))
        if c["status"] not in ("idle", "to_pickup", "to_dropoff"):
            raise Fail("%s: bad courier status %r" % (where, c["status"]))
        loc = c["location"]
        if not (isinstance(loc, dict) and set(loc) == {"x", "y"} and is_int(loc["x"]) and is_int(loc["y"])):
            raise Fail("%s: bad location %r" % (where, loc))
        if not is_int(c["delivered_count"]): raise Fail("%s: delivered_count must be int" % where)
        if not (is_int(c["capacity"]) and 1 <= c["capacity"] <= 4): raise Fail("%s: capacity must be an integer 1..4: %r" % (where, c))
        if not (isinstance(c["order_ids"], list) and all(isinstance(x, str) for x in c["order_ids"])):
            raise Fail("%s: order_ids must be a list of ids" % where)
        route = c["route"]
        if not (isinstance(route, list) and all(isinstance(x, dict) and set(x) == {"order_id", "action"} and x["action"] in ("pickup", "dropoff") for x in route)):
            raise Fail("%s: route must be a list of {order_id, action}: %r" % (where, route))
        if len(c["order_ids"]) > c["capacity"]: raise Fail("%s: §Capacity 2: holds %d orders, capacity %d" % (where, len(c["order_ids"]), c["capacity"]))
        want = "idle" if not route else ("to_pickup" if route[0]["action"] == "pickup" else "to_dropoff")
        if c["status"] != want: raise Fail("%s: status %r must follow the first stop of the route %r" % (where, c["status"], route[:1]))
        if c["order_id"] != (route[0]["order_id"] if route else None): raise Fail("%s: order_id must be the first stop's order or null: %r" % (where, c))
        sh = c["shift"]
        if not (sh is None or (isinstance(sh, dict) and set(sh) == {"start", "end"} and is_int(sh["start"]) and is_int(sh["end"]))):
            raise Fail("%s: shift must be null or {start, end} integers: %r" % (where, sh))
        held = set(c["order_ids"])
        needed = [x for x in route]
        if {x["order_id"] for x in route} != held: raise Fail("%s: route stops %r do not cover exactly the held orders %r" % (where, route, c["order_ids"]))

    def _struct(self, ds, routes):
        if not isinstance(ds, list): raise Fail("dispatches must be an array")
        for d in ds:
            if not (isinstance(d, dict) and set(d) == {"courier_id", "order_id"}):
                raise Fail("a dispatch is exactly {courier_id, order_id} (§8), got %r" % (d,))
        if len({d["order_id"] for d in ds}) != len(ds):
            raise Fail("§8: one response never names an order twice: %r" % (ds,))
        if not isinstance(routes, list): raise Fail("routes must be an array")
        seen = set()
        for r in routes:
            if not (isinstance(r, dict) and set(r) == {"courier_id", "stops"} and isinstance(r["stops"], list)
                    and all(isinstance(x, dict) and set(x) == {"order_id", "action"} and x["action"] in ("pickup", "dropoff") for x in r["stops"])):
                raise Fail("a routes item is exactly {courier_id, stops:[{order_id, action}]}, got %r" % (r,))
            if r["courier_id"] in seen: raise Fail("Routes: a response names a courier at most once in routes: %r" % (routes,))
            seen.add(r["courier_id"])

    @staticmethod
    def on_shift(c, t):
        sh = c["shift"]
        return sh is None or (sh["start"] <= t < sh["end"])

    def _needed(self, held, picked):
        """exact multiset of stops a courier's route must hold"""
        out = []
        for o in held:
            if o not in picked: out.append((o, "pickup"))
            out.append((o, "dropoff"))
        return out

    def _valid_route(self, stops, held, picked):
        if sorted(stops) != sorted(self._needed(held, picked)): return False
        pos = {s: i for i, s in enumerate(stops)}
        for o in held:
            if (o, "pickup") in pos and pos[(o, "pickup")] > pos[(o, "dropoff")]: return False
        return True

    def _apply(self, ds, routes, at, reporter, report, placed_order, courier_obj):
        T = max(self.max_at, at) if is_int(at) else self.max_at      # dispatches are made at the highest accepted at
        self.max_at = T
        before = {k: list(v["route"]) for k, v in self.couriers.items()}
        picked = {oid for oid, o in self.orders.items() if o["status"] == "picked_up"}
        if report is not None:
            ev, oid = report
            c = self.couriers[reporter]
            stop = (oid, "pickup" if ev == "picked_up" else "dropoff")
            if not c["route"] or c["route"][0] != stop:
                raise Fail("Reports: a report was accepted but %r is not the first stop of courier %s route %r" % (stop, reporter, c["route"][:2]))
            c["route"].pop(0)
            o = self.orders[oid]
            if ev == "picked_up":
                o["status"] = "picked_up"; picked.add(oid); c["loc"] = self.rests[o["rest"]]
            else:
                o["status"] = "delivered"; c["held"].remove(oid); picked.discard(oid); c["loc"] = o["drop"]
        # dispatches
        for d in ds:
            c = self.couriers.get(d["courier_id"]); o = self.orders.get(d["order_id"])
            if c is None or o is None: raise Fail("dispatch names an unknown courier/order: %r" % (d,))
            if is_int(at) and not (self.on_shift(c, at) and self.on_shift(c, T)):
                raise Fail("Shifts: dispatch to courier %s who is not on shift (shift %r) at request at=%r / dispatch time %r: %r" % (d["courier_id"], c["shift"], at, T, d))
            if len(c["held"]) >= c["cap"]:
                raise Fail("§Capacity 3: dispatch to courier %s that already holds %d of capacity %d: %r" % (d["courier_id"], len(c["held"]), c["cap"], d))
            if o["status"] != "placed":
                raise Fail("§1.1/§Capacity 3: dispatch of an order already %s: %r" % (o["status"], d))
            c["held"].append(d["order_id"]); c["route"] += [(d["order_id"], "pickup"), (d["order_id"], "dropoff")]
            o["status"] = "dispatched"; o["courier"] = d["courier_id"]
        # routes
        for r in routes:
            cid = r["courier_id"]; c = self.couriers.get(cid)
            if c is None: raise Fail("routes item for an unknown courier %r" % cid)
            stops = [(x["order_id"], x["action"]) for x in r["stops"]]
            if not self._valid_route(stops, c["held"], picked):
                raise Fail("Routes: route for %s is not a valid route for the orders it holds %r (picked up %r): %r" % (cid, c["held"], sorted(picked & set(c["held"])), stops))
            if cid != reporter and before[cid] and stops[:1] != before[cid][:1]:
                raise Fail("Routes: a courier on its way keeps its next stop: %s was on its way to %r, new route starts %r" % (cid, before[cid][0], stops[:1]))
            if stops == before[cid]:
                raise Fail("R10: routes item for %s repeats its unchanged route %r" % (cid, stops))
            c["route"] = stops
        hit = {r["courier_id"] for r in routes}
        for cid, c in self.couriers.items():
            if c["route"] != before[cid] and cid not in hit:
                raise Fail("R10: courier %s route changed (%r -> %r) but the response has no routes item for it" % (cid, before[cid], c["route"]))
            if not self._valid_route(c["route"], c["held"], picked):
                raise Fail("Routes: courier %s route %r is not exactly the stops of its held orders %r" % (cid, c["route"], c["held"]))
        # placed order consistency
        if placed_order is not None:
            mine = [d for d in ds if d["order_id"] == placed_order["order_id"]]
            if mine and placed_order["status"] != "dispatched":
                raise Fail("§6: response dispatches the order, so it must show 'dispatched': %r" % (placed_order,))
            if not mine and placed_order["status"] != "placed":
                raise Fail("§6: order not dispatched by this response must be 'placed': %r" % (placed_order,))
            if mine and not (placed_order["courier_id"] == mine[0]["courier_id"] and placed_order["dispatched_at"] == at):
                raise Fail("§8: dispatched order must carry courier_id and dispatched_at = at: %r" % (placed_order,))
        if courier_obj is not None:
            m = self.couriers[courier_obj["courier_id"]]
            if courier_obj["route"] != [{"order_id": o, "action": a} for o, a in m["route"]]:
                raise Fail("Reports: courier shown must have the route this response leaves it with: %r vs %r" % (courier_obj["route"], m["route"]))
            if courier_obj["order_ids"] != m["held"]:
                raise Fail("Reports: courier order_ids %r != held %r" % (courier_obj["order_ids"], m["held"]))
        # §1.4 (idle = holds no order)
        if is_int(at):
            idle = [k for k, v in self.couriers.items() if not v["held"] and self.on_shift(v, at) and self.on_shift(v, T)]
            if idle:
                for oid, o in self.orders.items():
                    if o["status"] == "placed" and o["promised_by"] < T:
                        raise Fail("§1.4: response at=%d (dispatch time %d) leaves on-shift courier(s) %s holding nothing while order %s is undispatched past promised_by=%d"
                                   % (at, T, idle[:3], oid, o["promised_by"]))


class Svc:
    def __init__(self, base):
        u = urllib.parse.urlparse(base)
        self.host, self.port = u.hostname, u.port or 80
        self.mon = Monitor()
        self.n = itertools.count(1)
        self.tag = "k%d-" % (os.getpid() % 100000)
        self.world = None
        self.seen_keys = {}
        self.hi = 0
        self.listeners = []
        self.leave = {}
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
                self.mon.observe(method, path, req, resp, replay=replay)
                if resp.status in (200, 201) and method == "POST" and is_int(req.get("at")) and not path.startswith("/_test"):
                    self.hi = max(self.hi, req["at"])
                    self._track_leave(req["at"], resp)
                    for fn in self.listeners: fn(req["at"], resp)
        return resp

    def _track_leave(self, at, resp):
        # §Routes: a courier given a route leaves at that response's `at` (kept while it is on its way)
        b = resp.body
        if not isinstance(b, dict): return
        for r in b.get("routes", []) or []:
            cid = r.get("courier_id")
            if cid not in self.leave: continue
            if r["stops"]:
                if self.leave[cid] is None: self.leave[cid] = self.hi      # dispatches are made at the highest accepted at
            else:
                self.leave[cid] = None

    # ---- world
    def reset(self, world=None):
        w = world or std_world()
        r = self.call("POST", "/_test/reset", body=w)
        eq(r.status, 204, "POST /_test/reset")
        self.world = w
        self.seen_keys = {}
        self.hi = 0
        self.listeners = []
        self.leave = {c["courier_id"]: None for c in w["couriers"]}
        self.mon.seed(w)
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


def crec(cid, loc, cap=1, order_ids=(), route=(), delivered=0, shift=None):
    """expected stage-2 courier record"""
    route = [{"order_id": o, "action": a} for o, a in route]
    st = "idle" if not route else ("to_pickup" if route[0]["action"] == "pickup" else "to_dropoff")
    return {"courier_id": cid, "status": st, "location": loc, "order_id": route[0]["order_id"] if route else None,
            "delivered_count": delivered, "capacity": cap, "order_ids": list(order_ids), "route": route, "shift": shift}
