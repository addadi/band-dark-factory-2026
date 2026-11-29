"""Optimizer lab driver: play judged-kind days against a policy, in-process (default) or over HTTP.
usage: lab.py <policy-module-path-or-name> <set> [--core path/to/app] [--http URL]"""
import argparse, importlib, importlib.util, json, sys, time
sys.path.insert(0, "/home/guy/src/tlv-buildathon-2026/challenges/dispatch/test")
import world

# Yardstick (stage 1). Sizes span the allowed range: up to 300 restaurants, 200 couriers, 5,000 orders.
SIZES = {
    "small":   dict(orders=40,   couriers=2,   restaurants=3,   customers=5),
    "typical": dict(),  # make_day defaults: 3000 orders, 120 couriers, 120 restaurants
    "largest": dict(orders=5000, couriers=200, restaurants=300, customers=200),
    "tight":   dict(orders=5000, couriers=60,  restaurants=300, customers=200),
    "light":   dict(orders=500,  couriers=200, restaurants=300, customers=50),
}
SETS = {
    "tune":    [(s, z) for z in SIZES for s in (11, 12)],
    "holdout": [(s, z) for z in SIZES for s in (101, 102, 103, 104)],
    "final":   [(s, z) for z in SIZES for s in (9001, 9002)],
}


def load(spec):
    if spec.endswith(".py"):
        sp = importlib.util.spec_from_file_location("pol_" + str(abs(hash(spec))), spec)
        m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
    return importlib.import_module(spec)


def day_value(res):
    return sum(world.value(o["price"], o["promised_by"], o["delivered_at"]) for o in res.orders.values()
               if o.get("cancelled_at") is None)


def play_one(seed, size, policy, core, http=None):
    day = world.make_day(seed, stage=4, **SIZES[size])
    top = sum(o["price"] for o in day["orders"])
    if http:
        class TH(world.Http):
            slowest = 0.0
            def post(self, *a, **k):
                t0 = time.perf_counter(); r = super().post(*a, **k)
                self.slowest = max(self.slowest, time.perf_counter() - t0); return r
            def get(self, *a, **k):
                t0 = time.perf_counter(); r = super().get(*a, **k)
                self.slowest = max(self.slowest, time.perf_counter() - t0); return r
        svc = TH(http)
    else:
        import inproc
        svc = inproc.InProc(core, policy)
    t = time.time()
    err = None
    try:
        res = world.World(day, svc, stage=4).play()
        v = day_value(res)
        summ = core.summary(svc.st) if not http else svc.get("/summary", day["reset"]["ops_token"])
    except Exception as e:  # a broken day
        err, v, res, summ = repr(e)[:200], None, None, None
    loss = None
    if res:
        acc = sum(o["price"] for o in res.orders.values())
        vals = [(o, world.value(o["price"], o["promised_by"], o["delivered_at"])) for o in res.orders.values()
                if o.get("cancelled_at") is None]
        loss = {"refused": top - acc, "late": sum(o["price"] - x for o, x in vals if x >= 0),
                "failed": sum(o["price"] - x for o, x in vals if x < 0),
                "n_late": sum(1 for o, x in vals if 0 <= x < o["price"]), "n_failed": sum(1 for o, x in vals if x < 0)}
    return {"seed": seed, "size": size, "value": v, "pct": v and round(100 * v / top, 2), "loss": loss, "top": top, "refused": res.refused if res else None,
            "accepted": len(res.orders) if res else None, "summary_value": summ and summ["value"],
            "guard": (svc.st.policy.get("_guard") if not http and svc.st else None),
            "slowest_ms": round(getattr(svc, "slowest", 0) * 1000, 1), "secs": round(time.time() - t, 1), "error": err}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("policy"); ap.add_argument("set"); ap.add_argument("--core"); ap.add_argument("--http")
    ap.add_argument("--only"); ap.add_argument("--seeds")
    a = ap.parse_args()
    if a.http:
        core = None
    elif a.core:
        sys.path.insert(0, a.core)  # dir containing app/
        core = importlib.import_module("app.core")
    else:
        import minicore4 as core
    pol = None if a.http else load(a.policy)
    if a.core and not a.http:
        core.policy_select.get = lambda: pol
    for seed, size in SETS[a.set]:
        if a.only and size not in a.only.split(","):
            continue
        if a.seeds and str(seed) not in a.seeds.split(","):
            continue
        r = play_one(seed, size, pol, core, a.http)
        print(json.dumps(r), flush=True)


if __name__ == "__main__":
    main()
