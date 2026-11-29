import sys, os, time, importlib, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib
REG = []
SLICES = {  # slice id -> sections it delivers
    "A1": ["S2", "S4", "S5", "CAPA", "PST"], "B1": ["S3", "S6", "S8", "S1", "CAP", "REP", "RTE", "GRD", "S7"], "A2": ["S10", "S3", "S2", "UPG"],
    "B2": ["S7", "S9", "S6", "PAY", "PST"], "B3": ["S12"], "A3": ["S11", "S6", "S9", "CON"], "A4": ["S2"], "O1": ["S12", "POL"],
}
def test(tid, clause, kind="explicit"):
    def deco(f):
        REG.append((tid, clause, kind, f)); return f
    return deco
def section(tid):
    return tid.split(".")[0]

def main():
    if len(sys.argv) < 2:
        print("usage: run.sh <base-url> [ids: test ids, id prefixes, sections S4, slices A1..]"); sys.exit(2)
    base = sys.argv[1].rstrip("/")
    want = sys.argv[2:]
    here = os.path.dirname(os.path.abspath(__file__))
    for f in sorted(os.listdir(here)):
        if (f.startswith("t_") or f.startswith("t2_") or f.startswith("t3_") or f.startswith("t4_")) and f.endswith(".py"):
            importlib.import_module(f[:-3])
    secs = set()
    for w in want:
        if w in SLICES: secs.update(SLICES[w])
    def sel(tid):
        if not want: return True
        sec = section(tid)
        return sec in secs or any(tid == w or tid.startswith(w) or sec == w for w in want)
    svc = lib.Svc(base)
    svc.base_url = base
    ctx = type("Ctx", (), {"svc": svc, "base": base})
    run = passed = failed = skipped = 0
    covered, failedids = set(), []
    for tid, clause, kind, f in REG:
        if not sel(tid): continue
        run += 1
        t0 = time.time()
        try:
            f(svc)
            passed += 1; covered.add(tid); print("PASS %s (%.2fs)" % (tid, time.time() - t0))
        except lib.Skip as e:
            run -= 1; skipped += 1; print("SKIP %s: %s" % (tid, e))
        except Exception as e:
            failed += 1; failedids.append(tid)
            tb = traceback.extract_tb(sys.exc_info()[2])[-1]
            print("FAIL %s [%s]\n     clause: %s\n     %s: %s  (%s:%d)" % (tid, kind, clause, type(e).__name__, e, tb.filename.split("/")[-1], tb.lineno))
    print("run %d passed %d failed %d skipped %d" % (run, passed, failed, skipped))
    print("covered (passing): " + " ".join(sorted(covered)))
    if failedids: print("failing: " + " ".join(failedids))
    print("monitor: %d responses checked against the §1/§4/§6/§7/§8 invariants" % svc.mon.seen)
    sys.exit(1 if failed else 0)
if __name__ == "__main__":
    # make the tests' `from runner import test` resolve to this module instance
    sys.modules["runner"] = sys.modules["__main__"]
    main()
