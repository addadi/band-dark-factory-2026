"""Body, header and query validation (§4, §6, §7, §8, §9, §10). Pure functions: raise Invalid on any failure."""
import json

GRID = 400
ORDER_STATUSES = ("placed", "dispatched", "picked_up", "delivered")
EVENTS = ("picked_up", "delivered")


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
    obj(body, ("restaurant_id", "dropoff", "price", "at"))
    rid = body["restaurant_id"]
    if type(rid) is not str or rid not in restaurants:
        raise Invalid("unknown restaurant_id")
    location(body["dropoff"], "dropoff")
    int_range(body["price"], 1000, 100000, "price")
    at_field(body["at"])
    return body


def report_body(body):
    obj(body, ("event", "order_id", "at"))
    if body["event"] not in EVENTS or type(body["event"]) is not str:
        raise Invalid("event must be picked_up or delivered")
    if type(body["order_id"]) is not str:
        raise Invalid("order_id must be a string")
    at_field(body["at"])
    return body


def tick_body(body):
    obj(body, ("at",))
    at_field(body["at"])
    return body


def reset_body(body):
    obj(body, ("restaurants", "couriers", "customers", "ops_token"))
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
        obj(c, ("courier_id", "location", "token"), w, optional=("capacity",))
        nonempty_str(c["courier_id"], w + ".courier_id")
        location(c["location"], w + ".location")
        nonempty_str(c["token"], w + ".token")
        if "capacity" in c:
            int_range(c["capacity"], 1, 4, w + ".capacity")
    for i, c in enumerate(body["customers"]):
        w = f"customers[{i}]"
        obj(c, ("customer_id", "token"), w)
        nonempty_str(c["customer_id"], w + ".customer_id")
        nonempty_str(c["token"], w + ".token")
    nonempty_str(body["ops_token"], "ops_token")
    _unique([r["restaurant_id"] for r in body["restaurants"]], "restaurant_id")
    _unique([c["courier_id"] for c in body["couriers"]], "courier_id")
    _unique([c["customer_id"] for c in body["customers"]], "customer_id")
    _unique([c["token"] for c in body["couriers"]] + [c["token"] for c in body["customers"]]
            + [body["ops_token"]], "token")
    return body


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
