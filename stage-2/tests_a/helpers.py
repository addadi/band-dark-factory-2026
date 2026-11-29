"""In-process server on Builder A's ports (19200-19299) with a temp DATA_DIR."""
import http.client
import itertools
import json
import os
import shutil
import tempfile
import threading

from app import server

_ports = itertools.count(19200 + (os.getpid() % 50))

RESET = {
    "restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600},
                    {"restaurant_id": "r2", "location": {"x": 300, "y": 300}, "prep_seconds": 300}],
    "couriers": [{"courier_id": "c1", "location": {"x": 3, "y": 40}, "token": "k1"},
                 {"courier_id": "c2", "location": {"x": 200, "y": 200}, "token": "k2"}],
    "customers": [{"customer_id": "u1", "token": "t1"}, {"customer_id": "u2", "token": "t2"}],
    "ops_token": "op",
}


class Svc:
    def __init__(self, data_dir=None):
        self.own_dir = data_dir is None
        self.dir = data_dir or tempfile.mkdtemp(prefix="dx-builder-a-", dir="/var/tmp/dx-builder-a")
        self.start()

    def start(self):
        for _ in range(20):
            self.port = next(_ports)
            try:
                self.srv = server.make_server(self.port, self.dir)
                break
            except OSError:
                continue
        self.t = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.t.start()

    def crash(self):
        """Stop serving without any shutdown hook of the store (memory dropped, files as they are)."""
        self.srv.shutdown()
        self.srv.server_close()
        if server.STORE.fd is not None:
            import os
            os.close(server.STORE.fd)  # file handle only; nothing is lost that a response depended on
            server.STORE.fd = None

    def restart(self):
        self.crash()
        self.start()

    def close(self):
        self.crash()
        if self.own_dir:
            shutil.rmtree(self.dir, ignore_errors=True)

    def req(self, method, path, body=None, token=None, key=None, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {}
        if token is not None:
            h["Authorization"] = f"Bearer {token}"
        if key is not None:
            h["Idempotency-Key"] = key
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        if data is not None:
            h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        payload = r.read()
        c.close()
        return r.status, (json.loads(payload) if payload else None)


os.makedirs("/var/tmp/dx-builder-a", exist_ok=True)
