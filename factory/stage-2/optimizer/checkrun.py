import sys, json, importlib
sys.path.insert(0, "/var/tmp/dx-optimizer/lab2")
import lab
C = sys.argv[1]; sys.path.insert(0, C)
core = importlib.import_module("app.core")
pol = lab.load("/var/tmp/dx-optimizer/lab2/" + (sys.argv[5] if len(sys.argv) > 5 else "cand/check_fast.py"))
core.policy_select.get = lambda: pol
for seed, size in lab.SETS[sys.argv[2]]:
    if size not in sys.argv[3].split(","):
        continue
    if len(sys.argv) > 4 and str(seed) not in sys.argv[4].split(","):
        continue
    for k in ("n", "ref", "fast", "ref_max", "fast_max"):
        pol.STATS[k] = 0
    r = lab.play_one(seed, size, pol, core)
    s = pol.STATS
    print(json.dumps({"seed": seed, "size": size, "value": r["value"], "error": r["error"], "admits": s["n"],
                      "ref_ms_total": round(s["ref"]*1000), "fast_ms_total": round(s["fast"]*1000),
                      "ref_max_ms": round(s["ref_max"]*1000, 1), "fast_max_ms": round(s["fast_max"]*1000, 1)}), flush=True)
