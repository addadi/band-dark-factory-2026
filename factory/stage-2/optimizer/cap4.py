import sys, time, json
sys.path.insert(0, "/home/guy/src/tlv-buildathon-2026/challenges/dispatch/test")
import world, importlib, lab, inproc
C = sys.argv[1]; sys.path.insert(0, C)
core = importlib.import_module("app.core")
pol = lab.load(sys.argv[2])
core.policy_select.get = lambda: pol
day = world.make_day(int(sys.argv[3]), stage=2, **lab.SIZES["largest"])
for c in day["reset"]["couriers"]:
    c["capacity"] = 4
svc = inproc.InProc(core, pol)
times = []
orig = svc.post
def post(*a, **k):
    t = time.perf_counter(); r = orig(*a, **k); times.append((time.perf_counter() - t, a[0])); return r
svc.post = post
t0 = time.time()
res = world.World(day, svc, stage=2).play()
ts = sorted(x for x, p in times if p == "/orders")
print(json.dumps({"value": lab.day_value(res), "orders_p99_ms": round(ts[int(len(ts)*0.99)]*1000, 1), "max_ms": round(max(t for t, _ in times)*1000, 1),
                  "secs": round(time.time()-t0, 1)}))
