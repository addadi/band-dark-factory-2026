"""Shared helpers for the stage-2 auditor probes (stdlib only)."""
import http.client, json, urllib.parse

def mk(url):
    u = urllib.parse.urlparse(url)
    def call(method, path, body=None, token=None, key=None, raw=None, rawresp=False):
        c = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
        h = {}
        if token is not None: h["Authorization"] = "Bearer " + token
        if key is not None: h["Idempotency-Key"] = key
        data = raw
        if body is not None:
            data = json.dumps(body); h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse(); t = r.read(); c.close()
        if rawresp: return r.status, t
        try: j = json.loads(t) if t else None
        except Exception: j = {"_raw": t.decode("utf-8", "replace")}
        return r.status, j
    return call

def travel(a, b): return 20 * (abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]))
def blocks(a, b): return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])

def split(price, rl, dl, pay):
    rest = price * 70 // 100
    cour = min(600 + pay, price - rest)
    return rest, cour, price - rest - cour

def value(o, as_of=None):
    """§9 value of order dict o (with true delivered_at or None) as of as_of (None = never past)."""
    pb = o["promised_by"]; d = o["delivered_at"]
    if d is not None and (as_of is None or d <= as_of):
        late = d - pb
        if late <= 0: return o["price"]
        if late <= 1800: return o["price"] * (1800 - late) // 1800
        return -(o["price"] // 2)
    if as_of is not None and as_of > pb + 1800: return -(o["price"] // 2)
    return None

# ---- stage 3 helpers ----
def rate(traffic, t):
    r = traffic[0]["seconds_per_block"]
    for e in traffic:
        if e["from"] <= t: r = e["seconds_per_block"]
    return r

def eta_oracle(couriers_state, orders, traffic, max_at):
    """couriers_state: {cid: {"route": [...], "depart_at", "depart_from"}}; orders: {oid: order dict (ready_at, dropoff, restaurant_id)};
    rest: restaurant locations in orders[oid]["_rloc"].  Returns {oid: eta} for orders in routes (spec: Delivery estimates, R15)."""
    out = {}
    for cid, c in couriers_state.items():
        if not c["route"]: continue
        t = c["depart_at"]; loc = c["depart_from"]
        for st in c["route"]:
            o = orders[st["order_id"]]
            tgt = o["_rloc"] if st["action"] == "pickup" else o["dropoff"]
            arrive = t + rate(traffic, t) * blocks(loc, tgt)
            if st["action"] == "pickup": arrive = max(arrive, o["ready_at"])
            made = max(arrive, max_at)
            if st["action"] == "dropoff": out[st["order_id"]] = made
            t = made; loc = tgt
    return out
