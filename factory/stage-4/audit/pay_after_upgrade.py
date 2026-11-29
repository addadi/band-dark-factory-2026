import json, os, subprocess, sys, tempfile, time, shutil
sys.path.insert(0, "/var/tmp/band-v7/result/factory/stage-4/audit")
from s2lib import mk, blocks
S4 = sys.argv[1]; REPO = "/var/tmp/band-v7/result"; tmp = tempfile.mkdtemp(dir="/var/tmp/dx-auditor")
subprocess.run("git -C %s archive 903e78a0ed22bed570e0f28dc3e987add1abca9d stage-3 | tar -x -C %s" % (REPO, tmp), shell=True, check=True)
procs = []
def start(d, port):
    p = subprocess.Popen(["/usr/bin/python3.12", "-m", "app.server"], cwd=d, env=dict(PATH=os.environ["PATH"], PORT=str(port), DATA_DIR=tempfile.mkdtemp(dir=tmp), PYTHONDONTWRITEBYTECODE="1"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); procs.append(p)
    c = mk("http://127.0.0.1:%d" % port)
    for _ in range(100):
        try:
            if c("GET", "/health")[0] == 200: return c
        except Exception: time.sleep(0.1)
W = {"restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600}], "couriers": [{"courier_id": "c1", "location": {"x": 10, "y": 12}, "token": "tc1", "capacity": 2}, {"courier_id": "c2", "location": {"x": 300, "y": 300}, "token": "tc2"}],
     "customers": [{"customer_id": "u1", "token": "tu1"}], "ops_token": "tops"}
def drive(c, upto_delivered=1, with_import=None, undo=False):
    c("POST", "/_test/reset", W); k = [0]
    def key(): k[0] += 1; return "k%d" % k[0]
    for i, dr in enumerate(({"x": 30, "y": 12}, {"x": 12, "y": 40})):
        c("POST", "/orders", {"restaurant_id": "r1", "dropoff": dr, "price": 12000, "at": 100 + i}, "tu1", key())
    t = 800; done = 0; log = []
    while done < upto_delivered:
        cc = c("GET", "/couriers/c1", token="tops")[1]; st = cc["route"][0]; ev = {"pickup": "picked_up", "dropoff": "delivered"}[st["action"]]
        s, j = c("POST", "/couriers/c1/reports", {"event": ev, "order_id": st["order_id"], "at": t}, "tc1", key()); assert s == 200, (s, j)
        if ev == "delivered": done += 1; last = st["order_id"]
        t += 120
    return c, key, t, last
res = {}
try:
    # reference: everything on stage 4, undo the delivery, then finish
    ref = start(S4, 19570); c, key, t, last = drive(ref)
    c("POST", "/couriers/c1/reports", {"event": "undo", "order_id": last, "at": t}, "tc1", key()); t += 120
    while c("GET", "/couriers/c1", token="tops")[1]["route"]:
        st = c("GET", "/couriers/c1", token="tops")[1]["route"][0]; ev = {"pickup": "picked_up", "dropoff": "delivered"}[st["action"]]
        c("POST", "/couriers/c1/reports", {"event": ev, "order_id": st["order_id"], "at": t}, "tc1", key()); t += 120
    res["ref"] = [(e["order_id"], e["courier"]) for e in c("GET", "/ledger", token="tops")[1]["entries"]]
    # via stage-3 build -> export -> import -> undo -> finish
    old = start(tmp + "/stage-3", 19571); new = start(S4, 19572); c, key, t, last = drive(old)
    doc = old("GET", "/_test/export")[1]; assert new("POST", "/_test/import", doc)[0] == 204
    c = new; k = [100]
    def key2(): k[0] += 1; return "n%d" % k[0]
    s, j = c("POST", "/couriers/c1/reports", {"event": "undo", "order_id": last, "at": t}, "tc1", key2()); assert s == 200, (s, j); t += 120
    while c("GET", "/couriers/c1", token="tops")[1]["route"]:
        st = c("GET", "/couriers/c1", token="tops")[1]["route"][0]; ev = {"pickup": "picked_up", "dropoff": "delivered"}[st["action"]]
        c("POST", "/couriers/c1/reports", {"event": ev, "order_id": st["order_id"], "at": t}, "tc1", key2()); t += 120
    res["upg"] = [(e["order_id"], e["courier"]) for e in c("GET", "/ledger", token="tops")[1]["entries"]]
finally:
    for p in procs: p.terminate()
    time.sleep(0.3); shutil.rmtree(tmp, ignore_errors=True)
print(res); print("SAME" if res.get("ref") == res.get("upg") else "DIFFERENT")
