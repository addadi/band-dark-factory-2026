"""Body, header and query validation (§4, §6, §7, §8, §9, §10). Pure functions: raise Invalid on any failure."""
import json

GRID = 400
ORDER_STATUSES = ("placed", "dispatched", "picked_up", "delivered", "cancelled")
STOP_EVENTS = ("picked_up", "second_picked_up", "delivered", "undo")  # reports that name an order
EVENTS = STOP_EVENTS + ("offline",)


class Invalid(Exception):
    """422 validation_failed."""


def parse_json(raw: bytes):
    if not raw:
        raise Invalid("body is required")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Invalid("body is not utf-8")
    try:
        return json.loads(text, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise Invalid("body is not valid JSON")


def _reject_constant(name):
    raise ValueError(name)


def is_int(v) -> bool:
    return type(v) is int  # bool is a subclass of int and is rejected


def obj(v, required, where="body", optional=()):
    """v must be a dict with every key in `required`, optionally keys in `optional`, nothing else."""
    if type(v) is not dict:
        raise Invalid(f"{where} must be an object")
    for k in v:
        if k not in required and k not in optional:
            raise Invalid(f"{where}: unknown field {k!r}")
    for k in required:
        if k not in v:
            raise Invalid(f"{where}: missing field {k!r}")
    return v


def int_range(v, lo, hi, name):
    if not is_int(v):
        raise Invalid(f"{name} must be an integer")
    if v < lo or (hi is not None and v > hi):
        raise Invalid(f"{name} out of range")
    return v


def nonempty_str(v, name):
    if type(v) is not str or v == "":
        raise Invalid(f"{name} must be a non-empty string")
    return v


def location(v, name):
    obj(v, ("x", "y"), name)
    int_range(v["x"], 0, GRID - 1, name + ".x")
    int_range(v["y"], 0, GRID - 1, name + ".y")
    return v


def at_field(v):
    return int_range(v, 0, None, "at")


def order_body(body, restaurants):
    obj(body, ("restaurant_id", "dropoff", "price", "at"), optional=("scheduled_for", "second_restaurant_id"))
    rid = body["restaurant_id"]
    if type(rid) is not str or rid not in restaurants:
        raise Invalid("unknown restaurant_id")
    location(body["dropoff"], "dropoff")
    int_range(body["price"], 1000, 100000, "price")
    at_field(body["at"])
    if "second_restaurant_id" in body:  # stage 4: a known restaurant other than restaurant_id
        r2 = body["second_restaurant_id"]
        if type(r2) is not str or r2 not in restaurants or r2 == rid:
            raise Invalid("second_restaurant_id must be a known restaurant other than restaurant_id")
    if "scheduled_for" in body:  # stage 3: at least at + prep_seconds of the (first) restaurant
        int_range(body["scheduled_for"], body["at"] + restaurants[rid]["prep_seconds"], None, "scheduled_for")
    return body


def report_body(body):
    """Stage 4: picked_up, second_picked_up, delivered and undo name an order; offline has no order_id (422)."""
    if type(body) is not dict:
        raise Invalid("body must be an object")
    ev = body.get("event")
    if type(ev) is not str or ev not in EVENTS:
        raise Invalid("event must be one of " + ", ".join(EVENTS))
    if ev == "offline":
        obj(body, ("event", "at"))
    else:
        obj(body, ("event", "order_id", "at"))
        if type(body["order_id"]) is not str:
            raise Invalid("order_id must be a string")
    at_field(body["at"])
    return body


def tick_body(body):
    obj(body, ("at",))
    at_field(body["at"])
    return body


def reset_body(body):
    obj(body, ("restaurants", "couriers", "customers", "ops_token"), optional=("traffic",))
    for key in ("restaurants", "couriers", "customers"):
        if type(body[key]) is not list:
            raise Invalid(f"{key} must be an array")
    for i, r in enumerate(body["restaurants"]):
        w = f"restaurants[{i}]"
        obj(r, ("restaurant_id", "location", "prep_seconds"), w)
        nonempty_str(r["restaurant_id"], w + ".restaurant_id")
        location(r["location"], w + ".location")
        int_range(r["prep_seconds"], 0, None, w + ".prep_seconds")
    for i, c in enumerate(body["couriers"]):
        w = f"couriers[{i}]"
        obj(c, ("courier_id", "location", "token"), w, optional=("capacity", "shift"))
        nonempty_str(c["courier_id"], w + ".courier_id")
        location(c["location"], w + ".location")
        nonempty_str(c["token"], w + ".token")
        if "capacity" in c:
            int_range(c["capacity"], 1, 4, w + ".capacity")
        if "shift" in c:  # stage 3: {"start","end"} integers, 0 <= start < end
            obj(c["shift"], ("start", "end"), w + ".shift")
            int_range(c["shift"]["start"], 0, None, w + ".shift.start")
            int_range(c["shift"]["end"], c["shift"]["start"] + 1, None, w + ".shift.end")
    for i, c in enumerate(body["customers"]):
        w = f"customers[{i}]"
        obj(c, ("customer_id", "token"), w)
        nonempty_str(c["customer_id"], w + ".customer_id")
        nonempty_str(c["token"], w + ".token")
    nonempty_str(body["ops_token"], "ops_token")
    if "traffic" in body:
        traffic(body["traffic"])
    _unique([r["restaurant_id"] for r in body["restaurants"]], "restaurant_id")
    _unique([c["courier_id"] for c in body["couriers"]], "courier_id")
    _unique([c["customer_id"] for c in body["customers"]], "customer_id")
    _unique([c["token"] for c in body["couriers"]] + [c["token"] for c in body["customers"]]
            + [body["ops_token"]], "token")
    return body


def traffic(t):
    """Stage 3: at least one entry, first `from` 0, `from` strictly rising, seconds_per_block an integer 5..120."""
    if type(t) is not list or not t:
        raise Invalid("traffic must be a non-empty array")
    prev = None
    for i, e in enumerate(t):
        w = f"traffic[{i}]"
        obj(e, ("from", "seconds_per_block"), w)
        int_range(e["from"], 0, None, w + ".from")
        int_range(e["seconds_per_block"], 5, 120, w + ".seconds_per_block")
        if i == 0 and e["from"] != 0:
            raise Invalid("traffic[0].from must be 0")
        if prev is not None and e["from"] <= prev:
            raise Invalid(f"{w}.from must rise strictly")
        prev = e["from"]
    return t


def _unique(values, name):
    if len(set(values)) != len(values):
        raise Invalid(f"duplicate {name}")


def idempotency_key(headers_value):
    if headers_value is None:
        raise Invalid("Idempotency-Key header is required")
    if not (1 <= len(headers_value) <= 200):
        raise Invalid("Idempotency-Key must be 1 to 200 characters")
    return headers_value


def _one(query, name):
    vals = query.get(name)
    if vals is None:
        return None
    if len(vals) != 1:
        raise Invalid(f"{name} given more than once")
    return vals[0]


def limit_param(query):
    v = _one(query, "limit")
    if v is None:
        return 50
    if not v.isascii() or not v.isdigit():
        raise Invalid("limit must be an integer from 1 to 200")
    n = int(v)
    if not 1 <= n <= 200:
        raise Invalid("limit must be an integer from 1 to 200")
    return n


def after_param(query):
    return _one(query, "after")


def as_of_param(query, max_at):
    """Stage 2 'Reading the past': a plain decimal integer 0..max_at (R11), or None when absent."""
    v = _one(query, "as_of")
    if v is None:
        return None
    if not v.isascii() or not v.isdigit():
        raise Invalid("as_of must be an integer from 0 to the highest accepted at")
    n = int(v)
    if n > max_at:
        raise Invalid("as_of must be an integer from 0 to the highest accepted at")
    return n


def status_param(query):
    v = _one(query, "status")
    if v is not None and v not in ORDER_STATUSES:
        raise Invalid("unknown status")
    return v
