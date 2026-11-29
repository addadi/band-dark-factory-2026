from runner import test
from lib import *
from t_s3_s6 import body, post, D
from t_s11 import build, snap
import os, subprocess, time, threading, http.client

def restart(s, limit=60.0):
    cmd = os.environ.get("RESTART_CMD")
    if not cmd: raise Skip("RESTART_CMD not set (command that kill -9s and restarts the service on the same port)")
    t0 = time.time()
    p = subprocess.run(cmd, shell=True, capture_output=True, timeout=120)
    check(p.returncode == 0, "RESTART_CMD failed: %r" % p.stderr[-300:])
    while True:
        try:
            r = s.call("GET", "/health", monitor=False, timeout=2)
            if r.status == 200: break
        except Exception:
            pass
        check(time.time() - t0 < limit, "service not healthy %d s after restart (limit 60 s)" % limit)
        time.sleep(0.1)
    return time.time() - t0

@test("S2.1-restart-keeps-state", "§2 State survives a restart of the container, including one that gives the process no chance to shut down: every response the service has sent stays true after it")
def _(s):
    if not os.environ.get("RESTART_CMD"): raise Skip("RESTART_CMD not set")
    rec, at = build(s); s.tick(5000)
    before = snap(s)
    dt = restart(s)
    eq(snap(s), before, "state after restart")
    eq(s.summary()["at"], 5000, "highest at after restart")
    r = s.tick(4999); eq((r.status, r.code), (409, "stale_time"), "stale_time after restart")
    for k, b, r1 in rec:
        who = "u1" if r1.body["order"]["customer_id"] == "u1" else "u2"
        r2 = s.cust(who, "POST", "/orders", b, key=k); eq((r2.status, r2.body), (r1.status, r1.body), "§10 repeat after restart: " + k)
        eq(s.cust(who, "POST", "/orders", dict(b, price=b["price"] + 1), key=k).code, "idempotency_key_reuse", "reuse after restart")
    eq(len(s.all_orders()), len(before["orders"]), "no extra orders from replays")
    # old tokens still work; service keeps working
    o, _d = s.place("u1", "r1", D, 8000, 6000)
    ids = [x["order_id"] for x in s.all_orders()]; eq(len(ids), len(set(ids)), "unique ids after restart")
    print("     (restart to healthy: %.1f s)" % dt)

@test("S2.2-kill-under-load", "§2 every response sent before an abrupt kill stays true after it (kill -9 while 20 clients place orders)")
def _(s):
    if not os.environ.get("RESTART_CMD"): raise Skip("RESTART_CMD not set")
    s.reset(wide_world(40))
    got = []; lk = threading.Lock(); stop = threading.Event(); s.mon.paused = True
    def w(i):
        n = 0
        while not stop.is_set():
            n += 1; k = "L-%s-%d-%d" % (s.tag, i, n)
            b = body(at=100, price=5000 + i, dropoff={"x": 20 + n % 9, "y": 20})
            try:
                r = s.cust("u1", "POST", "/orders", b, key=k, monitor=False, timeout=3)
            except Exception:
                continue
            if r.status in (201, 409):
                with lk: got.append((k, b, r))
    ts = [threading.Thread(target=w, args=(i,)) for i in range(20)]
    [t.start() for t in ts]; time.sleep(1.5)
    restart(s)
    stop.set(); [t.join() for t in ts]; s.mon.paused = False
    acc = [(k, b, r) for k, b, r in got if r.status == 201]
    check(len(acc) > 10, "load generator got only %d accepted orders before the kill" % len(acc))
    stored = {o["order_id"]: o for o in s.all_orders()}
    bad = []
    for k, b, r in acc:
        o = r.body["order"]
        if o["order_id"] not in stored: bad.append("lost order %s (response was sent)" % o["order_id"])
    check(not bad, "\n       ".join(bad[:5]))
    for k, b, r in acc[:200]:
        r2 = s.cust("u1", "POST", "/orders", b, key=k)
        if (r2.status, r2.raw) != (r.status, r.raw): bad.append("repeat of %s differs after restart" % k)
    check(not bad, "\n       ".join(bad[:5]))
    from t_s3_s6 import audit_state; audit_state(s)
