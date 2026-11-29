"""HTTP layer (§2, §4, §5, §10, §11): routing, auth, check order, idempotency, journal-before-response."""
import json
import os
import socket
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import core, validate
from .store import Store, canonical
from .validate import Invalid

LOCK = threading.Lock()
try:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "console.html"), "rb") as _f:
        CONSOLE_HTML = _f.read()
except OSError:
    CONSOLE_HTML = b"<!doctype html><title>console</title><p>console not built</p>"
STORE: Store = None  # set by main() / make_server()


class Fail(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def err(status, code, message):
    return status, {"error": {"code": code, "message": message}}


# --------------------------------------------------------------------------------------------
# Routing: (method, path) -> (handler name, path args)
def route(method, path):
    parts = path.split("/")[1:]
    n = len(parts)
    if method == "GET":
        if path == "/health":
            return "health", ()
        if path == "/orders":
            return "list_orders", ()
        if n == 2 and parts[0] == "orders" and parts[1]:
            return "get_order", (parts[1],)
        if n == 2 and parts[0] == "couriers" and parts[1]:
            return "get_courier", (parts[1],)
        if path == "/couriers":
            return "list_couriers", ()
        if path == "/console":
            return "console", ()
        if path == "/summary":
            return "summary", ()
        if path == "/ledger":
            return "ledger", ()
        if path == "/_test/export":
            return "export", ()
    elif method == "POST":
        if path == "/orders":
            return "place_order", ()
        if n == 3 and parts[0] == "couriers" and parts[1] and parts[2] == "reports":
            return "report", (parts[1],)
        if path == "/ticks":
            return "tick", ()
        if n == 3 and parts[0] == "orders" and parts[1] and parts[2] == "cancel":
            return "cancel", (parts[1],)
        if path == "/_test/reset":
            return "reset", ()
        if path == "/_test/import":
            return "import", ()
    return None, ()


# Who may call what (§5). Value: roles allowed. Ownership is checked per handler (R1).
ROLES = {
    "place_order": {"customer"},
    "cancel": {"customer"},
    "get_order": {"customer", "ops"},
    "list_orders": {"ops"},
    "get_courier": {"courier", "ops"},
    "list_couriers": {"ops"},
    "report": {"courier"},
    "tick": {"ops"},
    "summary": {"ops"},
    "ledger": {"ops"},
}
MUTATING = {"place_order", "report", "tick", "cancel"}


def authenticate(st, header):
    if not header:
        raise Fail(401, "unauthenticated", "missing bearer token")
    # exact token after "Bearer " (scheme case-insensitive); no other normalisation: " tops" is not "tops" (§5)
    scheme, token = header[:7], header[7:]
    if scheme.lower() != "bearer " or not token:
        raise Fail(401, "unauthenticated", "missing bearer token")
    who = st.tokens.get(token)
    if who is None:
        raise Fail(401, "unauthenticated", "unknown token")
    return who


def authorize(name, who, args):
    """Role check, then ownership where the role may only act on itself (R1)."""
    role, cid = who
    if role not in ROLES[name]:
        raise Fail(403, "forbidden", "not allowed for this caller")
    if role == "courier" and name in ("get_courier", "report") and args[0] != cid:
        raise Fail(403, "forbidden", "a courier may act only on itself")


def handle(name, args, who, query, raw, idem_header, path):
    """Runs under LOCK. Returns (status, body_or_None). Journals a stored response before returning."""
    store = STORE
    st = store.st
    role, cid = who

    # path ids (§4: 404 after the caller check), then as_of (stage 2: checked after the order id)
    if name == "get_order":
        order = core.get_order(st, args[0])
        if order is None or (role == "customer" and order["customer_id"] != cid):
            raise Fail(404, "not_found", "unknown order")
        try:
            as_of = validate.as_of_param(query, st.max_at)
        except Invalid as e:
            raise Fail(422, "validation_failed", str(e))
        if as_of is None:
            return 200, order
        order = core.get_order(st, args[0], as_of=as_of)
        if order is None:  # placed after as_of
            raise Fail(404, "not_found", "the order was not placed by as_of")
        return 200, order
    if name == "get_courier":
        c = core.get_courier(st, args[0])
        if c is None:
            raise Fail(404, "not_found", "unknown courier")
        return 200, c
    if name == "report" and args[0] not in st.couriers:
        raise Fail(404, "not_found", "unknown courier")
    if name == "cancel":  # stage 4: another customer's (or an unknown) order is 404 to a customer
        o = st.orders.get(args[0])
        if o is None or o["customer_id"] != cid:
            raise Fail(404, "not_found", "unknown order")

    try:
        if name == "list_orders":
            status = validate.status_param(query)
            limit = validate.limit_param(query)
            after = validate.after_param(query)
            return 200, core.list_orders(st, status, limit, after)
        if name == "ledger":
            limit = validate.limit_param(query)
            after = validate.after_param(query)
            return 200, core.list_ledger(st, limit, after)
        if name == "summary":
            as_of = validate.as_of_param(query, st.max_at)
            return 200, (core.summary(st) if as_of is None else core.summary(st, as_of=as_of))
        if name == "list_couriers":
            return 200, {"couriers": [core.get_courier(st, c) for c in sorted(st.couriers)]}

        # mutating: body, then Idempotency-Key
        body = validate.parse_json(raw)
        if name == "place_order":
            validate.order_body(body, st.restaurants)
        elif name == "report":
            validate.report_body(body)
        else:  # tick and cancel bodies are both exactly {"at"}
            validate.tick_body(body)
        key = validate.idempotency_key(idem_header)
    except Invalid as e:
        raise Fail(422, "validation_failed", str(e))

    # repeated key (§10)
    body_c = canonical(body)
    prev = store.idem_get(role, cid, key)
    if prev is not None:
        p_path, p_body, p_status, p_resp = prev
        if p_path == path and p_body == body_c:
            return p_status, p_resp
        raise Fail(409, "idempotency_key_reuse", "key already used with another request")

    # stale_time (§3), then the state the request needs (core)
    at = body["at"]
    if name == "report":  # stage 3 'Late reports': a report is stale only below the courier's previous report
        stale = core.report_stale(st, args[0], body)  # (or, for picked_up, below dispatched_at); R16
    else:
        stale = at < st.max_at
    if stale:
        status, resp = err(409, "stale_time", f"at {at} is too early for this request")
    else:
        try:
            if name == "place_order":
                status, resp = core.place_order(st, cid, body)
            elif name == "report":
                status, resp = core.report(st, args[0], body)
            elif name == "cancel":
                status, resp = core.cancel(st, cid, args[0], body)
            else:
                status, resp = core.tick(st, body)
        except core.Refusal as r:
            status, resp = err(r.status, r.code, r.message)
    store.record([role, cid, key, path, body_c, status, resp])
    return status, resp


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "dispatch/1"
    sys_version = ""

    def setup(self):
        super().setup()
        try:
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass

    def log_message(self, fmt, *a):  # quiet
        pass

    def _read_body(self):
        te = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in te:
            chunks = []
            while True:
                line = self.rfile.readline(65537)
                size = int(line.split(b";")[0].strip() or b"0", 16)
                if size == 0:
                    while self.rfile.readline(65537) not in (b"\r\n", b"\n", b""):
                        pass
                    break
                chunks.append(self.rfile.read(size))
                self.rfile.readline(65537)
            return b"".join(chunks)
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n > 0 else b""

    def _send(self, status, body):
        if body is None:
            data = b""
        else:
            data = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode()
        self.send_response(status)
        if body is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        # headers + body in ONE write: two small writes on a keep-alive socket stall ~40 ms (Nagle + delayed ACK)
        self._headers_buffer.append(b"\r\n")
        self._headers_buffer.append(data)
        self.flush_headers()

    def _send_html(self, data: bytes):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._headers_buffer.append(b"\r\n")
        self._headers_buffer.append(data)
        self.flush_headers()

    def _dispatch(self, method):
        try:
            raw = self._read_body()
        except (ValueError, OSError):
            self.close_connection = True
            self._send(*err(400, "bad_request", "unreadable body"))
            return
        url = urlsplit(self.path)
        path = url.path
        name, args = route(method, path)
        if name is None:
            self._send(*err(404, "not_found", "no such endpoint"))
            return
        if name == "health":
            self._send(200, {"status": "ok"})
            return
        if name == "console":
            self._send_html(CONSOLE_HTML)
            return
        query = parse_qs(url.query, keep_blank_values=True)
        with LOCK:
            try:
                status, body = self._handle_locked(name, args, query, raw, path)
            except Fail as f:
                status, body = err(f.status, f.code, f.message)
            except core.Refusal as r:  # a refusal from a read (e.g. unknown `after`); core changed nothing
                status, body = err(r.status, r.code, r.message)
            except Exception:
                traceback.print_exc(file=sys.stderr)
                status, body = err(500, "internal", "internal error")
                try:
                    STORE.load()  # drop any un-journaled change: memory == disk again
                except Exception:
                    traceback.print_exc(file=sys.stderr)
            upto = STORE.written  # everything this response could have seen
        STORE.wait_durable(upto)  # §2: a response is sent only once what it shows is fsynced (group commit)
        self._send(status, body)

    def _handle_locked(self, name, args, query, raw, path):
        if name == "reset":
            try:
                body = validate.reset_body(validate.parse_json(raw))
                STORE.reset(body)
            except (Invalid, core.Refusal) as e:
                return err(422, "validation_failed", str(e))
            return 204, None
        if name == "export":
            return 200, STORE.export()
        if name == "import":
            try:
                STORE.import_doc(validate.parse_json(raw))
            except (Invalid, ValueError) as e:
                return err(422, "validation_failed", str(e))
            return 204, None
        who = authenticate(STORE.st, self.headers.get("Authorization"))
        authorize(name, who, args)
        return handle(name, args, who, query, raw, self.headers.get("Idempotency-Key"), path)

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def do_PATCH(self):
        self._dispatch("PATCH")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 256
    allow_reuse_address = True


def make_server(port, data_dir):
    global STORE
    STORE = Store(data_dir)
    return Server(("0.0.0.0", port), Handler)


def main():
    port = int(os.environ.get("PORT", "8080"))
    data_dir = os.environ.get("DATA_DIR", "/data")
    srv = make_server(port, data_dir)
    print(f"dispatch listening on :{port}, data in {data_dir}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
