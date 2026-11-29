#!/usr/bin/env python3
"""Console walk, stage 4 (adds summary-cancelled, cancelled option, second_pickup in routes; keeps courier-{id}-shift) (kickoff .venv python, PLAYWRIGHT_BROWSERS_PATH=/home/guy/.cache/ms-playwright).
usage: console_walk.py <base_url> <outdir>   — seeds a day through the API, walks every state at 390x844 and 1280x800.
States: S0 initial (nothing shown), S1 wrong token (console-error, nothing shown), S2 opened, S3 filter dispatched, S4 filter delivered,
S5 refresh after more activity keeps token+filter, S6 wrong token after success clears the day. Measures text/background contrast."""
import json, os, sys, urllib.request
from playwright.sync_api import sync_playwright
URL, OUT = sys.argv[1].rstrip("/"), sys.argv[2]
os.makedirs(OUT, exist_ok=True)
def api(m, p, body=None, tok=None, key=None):
    h = {"Content-Type": "application/json"}
    if tok: h["Authorization"] = "Bearer " + tok
    if key: h["Idempotency-Key"] = key
    rq = urllib.request.Request(URL + p, method=m, data=json.dumps(body).encode() if body is not None else None, headers=h)
    try:
        r = urllib.request.urlopen(rq); t = r.read(); return r.status, (json.loads(t) if t else None)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")
W = {"restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600}, {"restaurant_id": "r2", "location": {"x": 14, "y": 12}, "prep_seconds": 300}],
     "couriers": [{"courier_id": "c%02d" % i, "location": {"x": 10 + i, "y": 12}, "token": "tc%d" % i, "capacity": 1 + i % 3, **({"shift": {"start": 3600, "end": 28800}} if i % 2 == 0 else {})} for i in range(6)],
     "customers": [{"customer_id": "u1", "token": "tu1"}], "ops_token": "tops"}
api("POST", "/_test/reset", W)
for i in range(8):
    api("POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 20 + i, "y": 14}, "price": 9000 + 100 * i, "at": 100 + i}, "tu1", "o%d" % i)
api("POST", "/orders", {"restaurant_id": "r1", "second_restaurant_id": "r2", "dropoff": {"x": 30, "y": 20}, "price": 15000, "at": 108}, "tu1", "o-two")
api("POST", "/ticks", {"at": 200}, "tops", "t0")
_, _all = api("GET", "/orders?limit=200", tok="tops")
_pl = [o for o in _all["orders"] if o["status"] == "placed"]
if _pl: api("POST", "/orders/%s/cancel" % _pl[0]["order_id"], {"at": 201}, "tu1", "c0")
_, orders = api("GET", "/orders?limit=200", tok="tops")
oid0 = orders["orders"][0]["order_id"]
JS_CONTRAST = """() => {
 const lum=c=>{const [r,g,b]=c.match(/\\d+(\\.\\d+)?/g).slice(0,3).map(Number).map(v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)});return 0.2126*r+0.7152*g+0.0722*b};
 const bg=e=>{while(e){const c=getComputedStyle(e).backgroundColor;const m=c.match(/[\\d.]+/g);if(m&&!(m.length==4&&+m[3]==0)&&c!='transparent')return c;e=e.parentElement}return 'rgb(255,255,255)'};
 let worst=21,who='';
 for(const e of document.querySelectorAll('body *')){
   if(!e.childNodes.length||![...e.childNodes].some(n=>n.nodeType==3&&n.textContent.trim()))continue;
   const cs=getComputedStyle(e); if(cs.visibility=='hidden'||cs.display=='none')continue;
   const a=lum(cs.color),b=lum(bg(e)),r=(Math.max(a,b)+0.05)/(Math.min(a,b)+0.05);
   if(r<worst){worst=r;who=e.tagName+' '+(e.getAttribute('data-testid')||'')+' '+e.textContent.trim().slice(0,30)}
 }
 return [worst,who]}"""
def tid(p, t): return p.locator('[data-testid="%s"]' % t)
def state(p):
    s = {}
    s["error_visible"] = tid(p, "console-error").count() > 0 and tid(p, "console-error").first.is_visible()
    s["error_text"] = tid(p, "console-error").first.inner_text() if s["error_visible"] else ""
    for k in ("summary-at", "summary-accepted", "summary-delivered", "summary-value"):
        s[k] = tid(p, k).first.inner_text() if tid(p, k).count() and tid(p, k).first.is_visible() else None
    s["couriers"] = tid(p, "couriers").first.locator("> *").count() if tid(p, "couriers").count() else 0
    s["orders"] = tid(p, "orders").first.locator("> *").count() if tid(p, "orders").count() else 0
    return s
res = []
def rec(name, ok, detail=""):
    res.append(ok); print(("PASS " if ok else "FAIL ") + name + ("" if ok else " :: " + str(detail)[:300]))
remote = []
with sync_playwright() as pw:
    b = pw.chromium.launch()
    for wname, (w, h) in {"phone": (390, 844), "desktop": (1280, 800)}.items():
        ctx = b.new_context(viewport={"width": w, "height": h}); p = ctx.new_page()
        p.on("request", lambda r: remote.append(r.url) if not r.url.startswith(URL) and not r.url.startswith("data:") else None)
        p.goto(URL + "/console"); p.wait_for_timeout(300)
        st = state(p); rec("[%s] S0 nothing shown before open" % wname, st["summary-at"] is None and st["couriers"] == 0 and st["orders"] == 0 and not st["error_visible"], st)
        p.screenshot(path="%s/%s-S0-initial.png" % (OUT, wname), full_page=True)
        tid(p, "console-token").fill("wrong"); tid(p, "console-open").click(); p.wait_for_timeout(500)
        st = state(p); rec("[%s] S1 wrong token: error, no day" % wname, st["error_visible"] and st["error_text"].strip() and st["summary-at"] is None and st["couriers"] == 0 and st["orders"] == 0, st)
        p.screenshot(path="%s/%s-S1-wrong-token.png" % (OUT, wname), full_page=True)
        tid(p, "console-token").fill("tops"); tid(p, "console-open").click(); p.wait_for_timeout(800)
        st = state(p); _, sm = api("GET", "/summary", tok="tops"); _, cs = api("GET", "/couriers", tok="tops")
        rec("[%s] S2 opened: summary equals API, no error" % wname, not st["error_visible"] and st["summary-at"] == str(sm["at"]) and st["summary-accepted"] == str(sm["accepted"])
            and st["summary-delivered"] == str(sm["delivered"]) and st["summary-value"] == str(sm["value"]), (st, sm))
        ids = [c["courier_id"] for c in cs["couriers"]]
        rows = tid(p, "couriers").first.locator("> *").evaluate_all("els=>els.map(e=>e.getAttribute('data-testid'))")
        rec("[%s] S2 courier rows in courier_id order" % wname, rows == ["courier-" + i for i in ids], rows)
        okc = True
        has_second = any(st_["action"] == "second_pickup" for c_ in cs["couriers"] for st_ in c_["route"])
        txt = " ".join(tid(p, "courier-%s-route" % c_["courier_id"]).inner_text() for c_ in cs["couriers"])
        rec("[%s] second_pickup shown as 'second_pickup oN' in a route (if the plan has one)" % wname, (not has_second) or "second_pickup o" in txt, txt[:200])
        for c in cs["couriers"]:
            i = c["courier_id"]
            load = "%d/%d" % (len(c["order_ids"]), c["capacity"]); route = " > ".join("%s %s" % (s_["action"], s_["order_id"]) for s_ in c["route"])
            if tid(p, "courier-%s-status" % i).inner_text().strip() != c["status"] or tid(p, "courier-%s-load" % i).inner_text().strip() != load or tid(p, "courier-%s-route" % i).inner_text().strip() != route:
                okc = False; print("   row mismatch", i, tid(p, "courier-%s-status" % i).inner_text(), tid(p, "courier-%s-load" % i).inner_text(), tid(p, "courier-%s-route" % i).inner_text(), c)
        rec("[%s] S2 courier status/load/route texts" % wname, okc)
        oks = True
        for c in cs["couriers"]:
            want = "%d-%d" % (c["shift"]["start"], c["shift"]["end"]) if c["shift"] else ""
            got = tid(p, "courier-%s-shift" % c["courier_id"]).inner_text().strip() if tid(p, "courier-%s-shift" % c["courier_id"]).count() else None
            if got != want: oks = False; print("   shift mismatch", c["courier_id"], repr(got), repr(want))
        rec("[%s] S2 courier-{id}-shift shows start-end, empty without a shift" % wname, oks)
        o_rows = tid(p, "orders").first.locator("> *").evaluate_all("els=>els.map(e=>e.getAttribute('data-testid'))")
        rec("[%s] S2 order rows = first 50 in order" % wname, o_rows == ["order-" + o["order_id"] for o in orders["orders"][:50]], o_rows)
        o0 = tid(p, "order-%s-courier" % oid0).inner_text().strip()
        _, ob = api("GET", "/orders/" + oid0, tok="tops")
        rec("[%s] S2 order courier text" % wname, o0 == (ob["courier_id"] or ""), (o0, ob["courier_id"]))
        opts = tid(p, "orders-status").first.locator("option").evaluate_all("els=>els.map(e=>e.value)")
        rec("[%s] orders-status options (six)" % wname, sorted(opts) == sorted(["", "placed", "dispatched", "picked_up", "delivered", "cancelled"]), opts)
        sc = tid(p, "summary-cancelled").inner_text().strip() if tid(p, "summary-cancelled").count() else None
        rec("[%s] summary-cancelled equals the API" % wname, sc == str(sm["cancelled"]), (sc, sm))
        p.screenshot(path="%s/%s-S2-opened.png" % (OUT, wname), full_page=True)
        cr = p.evaluate(JS_CONTRAST); rec("[%s] S2 minimum text contrast >= 4.5 (worst %.2f: %s)" % (wname, cr[0], cr[1]), cr[0] >= 4.5, cr)
        ov = p.evaluate("()=>document.documentElement.scrollWidth>window.innerWidth+1"); rec("[%s] S2 no horizontal overflow" % wname, not ov)
        tid(p, "orders-status").select_option("dispatched"); p.wait_for_timeout(600)
        _, lst = api("GET", "/orders?status=dispatched&limit=50", tok="tops")
        o_rows = tid(p, "orders").first.locator("> *").evaluate_all("els=>els.map(e=>e.getAttribute('data-testid'))")
        rec("[%s] S3 filter dispatched" % wname, o_rows == ["order-" + o["order_id"] for o in lst["orders"]], (o_rows, len(lst["orders"])))
        p.screenshot(path="%s/%s-S3-filter-dispatched.png" % (OUT, wname), full_page=True)
        tid(p, "orders-status").select_option("cancelled"); p.wait_for_timeout(600)
        _, lc = api("GET", "/orders?status=cancelled&limit=50", tok="tops")
        o_rows = tid(p, "orders").first.locator("> *").evaluate_all("els=>els.map(e=>e.getAttribute('data-testid'))")
        rec("[%s] filter cancelled" % wname, o_rows == ["order-" + o["order_id"] for o in lc["orders"]] and len(o_rows) >= 1, (o_rows, len(lc["orders"])))
        p.screenshot(path="%s/%s-S3b-filter-cancelled.png" % (OUT, wname), full_page=True)
        tid(p, "orders-status").select_option("delivered"); p.wait_for_timeout(600)
        o_rows = tid(p, "orders").first.locator("> *").count()
        rec("[%s] S4 filter delivered (empty ok)" % wname, o_rows == 0, o_rows)
        p.screenshot(path="%s/%s-S4-filter-delivered-empty.png" % (OUT, wname), full_page=True)
        # activity then refresh keeps token + filter
        tid(p, "orders-status").select_option("dispatched"); p.wait_for_timeout(300)
        api("POST", "/ticks", {"at": 260}, "tops", "t-%s" % wname)
        tid(p, "console-refresh").click(); p.wait_for_timeout(700)
        _, sm2 = api("GET", "/summary", tok="tops")
        st = state(p)
        rec("[%s] S5 refresh: summary at updated, filter kept, token kept" % wname, st["summary-at"] == str(sm2["at"]) and tid(p, "orders-status").input_value() == "dispatched" and tid(p, "console-token").input_value() == "tops", (st, tid(p, "orders-status").input_value()))
        p.screenshot(path="%s/%s-S5-refreshed.png" % (OUT, wname), full_page=True)
        tid(p, "console-token").fill("nope"); tid(p, "console-open").click(); p.wait_for_timeout(600)
        st = state(p); rec("[%s] S6 wrong token after success clears the day" % wname, st["error_visible"] and st["summary-at"] is None and st["couriers"] == 0 and st["orders"] == 0, st)
        p.screenshot(path="%s/%s-S6-error-after-open.png" % (OUT, wname), full_page=True)
        ctx.close()
    b.close()
rec("nothing loaded from another host", not remote, remote[:3])
print("SUMMARY pass=%d fail=%d" % (sum(res), len(res) - sum(res)))
sys.exit(0 if all(res) else 1)
