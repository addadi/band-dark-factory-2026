import sys, time, json, importlib
sys.path.insert(0, "/home/guy/src/tlv-buildathon-2026/challenges/dispatch/test")
import world, lab, inproc
C = sys.argv[1]; sys.path.insert(0, C)
core = importlib.import_module("app.core")
pol = lab.load(sys.argv[2])
core.policy_select.get = lambda: pol
day = world.make_day(1, stage=3, **lab.SIZES["largest"])
svc = inproc.InProc(core, pol)
times = {}
orig = svc.post
def post(path, *a, **k):
    t = time.perf_counter(); r = orig(path, *a, **k)
    kind = "orders" if path == "/orders" else "ticks" if path == "/ticks" else "reports"
    times.setdefault(kind, []).append(time.perf_counter() - t); return r
svc.post = post
res = world.World(day, svc, stage=3).play()
out = {"value": lab.day_value(res)}
for k, v in times.items():
    v.sort(); out[k] = {"n": len(v), "p50": round(v[len(v)//2]*1000, 2), "p99": round(v[int(len(v)*.99)]*1000, 1), "max": round(v[-1]*1000, 1)}
out["policy_json_bytes"] = len(json.dumps(svc.st.policy))
print(json.dumps(out))
