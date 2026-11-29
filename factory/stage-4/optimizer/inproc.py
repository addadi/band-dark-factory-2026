"""In-process stand-in for world.Http: routes the simulator's calls straight to a core module + policy module.
Used for fast value measurement; the HTTP path (labhttp) is the confirming measurement."""
import json, re, time


class InProc:
    def __init__(self, core, policy):
        self.core, self.policy = core, policy
        core.policy_select.get = lambda: policy
        self.st, self.idem = None, {}
        self.slowest = 0.0
        self.calls = 0

    def close(self):
        pass

    def reconnect(self):
        pass

    def reset(self, body):
        self.st = self.core.reset(json.loads(json.dumps(body)))
        self.idem = {}

    def _who(self, token):
        return self.st.tokens.get(token)

    def get(self, path, token, **params):
        st, c = self.st, self.core
        if path == "/summary":
            return c.summary(st, int(params["as_of"])) if "as_of" in params else c.summary(st)
        if path == "/couriers":
            return c.list_couriers(st)
        if path == "/orders":
            return c.list_orders(st, params.get("status"), int(params.get("limit", 50)), params.get("after"))
        if path == "/ledger":
            return c.list_ledger(st, int(params.get("limit", 50)), params.get("after"))
        m = re.fullmatch(r"/orders/([^/]+)", path)
        if m:
            return c.get_order(st, m.group(1), int(params["as_of"])) if "as_of" in params else c.get_order(st, m.group(1))
        m = re.fullmatch(r"/couriers/([^/]+)", path)
        if m:
            return c.get_courier(st, m.group(1))
        raise KeyError(path)

    def post(self, path, token, body, key):
        who = self._who(token)
        canon = json.dumps(body, sort_keys=True, separators=(",", ":"))
        k = (who, key)
        if k in self.idem:
            p, b, resp = self.idem[k]
            if p == path and b == canon:
                return resp
            return 409, {"error": {"code": "idempotency_key_reuse", "message": ""}}
        stale = body.get("at", 0) < self.st.max_at
        if path.endswith("/reports") and hasattr(self.core, "report_stale"):
            stale = self.core.report_stale(self.st, re.fullmatch(r"/couriers/([^/]+)/reports", path).group(1), body)
        if stale:
            resp = (409, {"error": {"code": "stale_time", "message": ""}})
            self.idem[k] = (path, canon, resp)
            return resp
        t0 = time.perf_counter()
        try:
            if path == "/orders":
                resp = self.core.place_order(self.st, who[1], body)
            elif path.endswith("/cancel"):
                resp = self.core.cancel(self.st, who[1], path.split("/")[2], body)
            elif path == "/ticks":
                resp = self.core.tick(self.st, body)
            else:
                cid = re.fullmatch(r"/couriers/([^/]+)/reports", path).group(1)
                resp = self.core.report(self.st, cid, body)
            resp = (resp[0], json.loads(json.dumps(resp[1])))
        except self.core.Refusal as e:
            resp = (e.status, {"error": {"code": e.code, "message": e.message}})
        dt = time.perf_counter() - t0
        self.slowest = max(self.slowest, dt)
        self.calls += 1
        if resp[0] in (200, 201, 409):
            self.idem[k] = (path, canon, resp)
        return resp
