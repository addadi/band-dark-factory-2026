"""Lab-only: runs policy_start decisions, asserting the fast best_insertion gives the same answer on every admit."""
import importlib.util, time
def _load(p, n):
    sp = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
S = _load("/var/tmp/band-v7/result/stage-2/app/policy_start.py", "ps_ref")
F = _load("/var/tmp/dx-optimizer/lab2/cand/start_fast.py", "ps_fast")
STATS = {"n": 0, "ref": 0.0, "fast": 0.0, "ref_max": 0.0, "fast_max": 0.0}
def admit(st, order, at):
    plans = S.plans_of(st)
    t0 = time.perf_counter(); a = S.best_insertion(st, plans, order, at); t1 = time.perf_counter()
    b = F.best_insertion(st, F.plans_of(st), order, at); t2 = time.perf_counter()
    if a != b:
        raise AssertionError(f"mismatch {order['order_id']} at {at}: {a} != {b}")
    STATS["n"] += 1; STATS["ref"] += t1 - t0; STATS["fast"] += t2 - t1
    STATS["ref_max"] = max(STATS["ref_max"], t1 - t0); STATS["fast_max"] = max(STATS["fast_max"], t2 - t1)
    return S.admit(st, order, at)
def plan(st, at, reporter=None):
    return S.plan(st, at, reporter)
