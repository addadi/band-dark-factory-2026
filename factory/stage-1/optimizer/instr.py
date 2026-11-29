"""Wrap a policy: record courier location at each dispatch to split courier time into deadhead / wait / leg."""
import sys, importlib, collections
sys.path.insert(0, "/home/guy/src/tlv-buildathon-2026/challenges/dispatch/test")
import world, lab
core_dir = sys.argv[2]
sys.path.insert(0, core_dir)
core = importlib.import_module("app.core")
base = lab.load(sys.argv[1])
LOG = {}
class W:
    admit = staticmethod(base.admit)
    @staticmethod
    def plan(st, at):
        ps = base.plan(st, at)
        for cid, oid in ps:
            LOG[oid] = dict(st.couriers[cid]["location"])
        return ps
core.policy_select.get = lambda: W
for seed, size in [(11, "typical"), (11, "tight")]:
    LOG.clear()
    day = world.make_day(seed, stage=1, **lab.SIZES[size])
    import inproc
    svc = inproc.InProc(core, W)
    res = world.World(day, svc, stage=1).play()
    st = svc.st
    dh = wt = lg = 0; n = 0; lateness = collections.Counter()
    for o in st.orders.values():
        if o["delivered_at"] is None or o["order_id"] not in LOG: continue
        rl = st.restaurants[o["restaurant_id"]]["location"]
        d = core.travel(LOG[o["order_id"]], rl) if hasattr(core, "travel") else 20*(abs(LOG[o["order_id"]]["x"]-rl["x"])+abs(LOG[o["order_id"]]["y"]-rl["y"]))
        dh += d; wt += o["picked_up_at"] - o["dispatched_at"] - d; lg += o["delivered_at"] - o["picked_up_at"]; n += 1
    C = len(st.couriers); L = day["length"]
    print(size, "n", n, "avg deadhead", dh//n, "wait", wt//n, "leg", lg//n, "busy share", round((dh+wt+lg)/(C*L), 3),
          "avg prep", sum(r["prep_seconds"] for r in st.restaurants.values())//len(st.restaurants))
