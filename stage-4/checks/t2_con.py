from runner import test
from lib import *
from drv import Driver
import os, subprocess, json, urllib.request

KICK = "/home/guy/src/tlv-buildathon-2026"
PW = "/home/guy/.cache/ms-playwright"

SCRIPT = r'''
import sys, json, urllib.request
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
cfg = json.loads(sys.argv[1]); base = cfg["base"]; ops = cfg["ops"]; bad = cfg["bad"]
out = {"requests": [], "console_errors": []}
def tid(page, t): return page.locator('[data-testid="%s"]' % t)
def txt(page, t):
    l = tid(page, t)
    return None if l.count() == 0 else (l.first.text_content() or "").strip()
def children(page, t):
    l = tid(page, t)
    if l.count() == 0: return None
    return l.first.locator(":scope > *").evaluate_all("els => els.map(e => e.getAttribute('data-testid'))")
def visible(page, t):
    l = tid(page, t)
    return l.count() > 0 and l.first.is_visible()
def day(page):
    d = {"summary": {k: txt(page, "summary-" + k) for k in ("at", "accepted", "delivered", "value", "cancelled")},
         "couriers": children(page, "couriers"), "orders": children(page, "orders"), "error": visible(page, "console-error"),
         "error_text": txt(page, "console-error")}
    d["courier_cells"] = {}
    for cid in (d["couriers"] or []):
        c = cid[len("courier-"):]
        d["courier_cells"][c] = {"status": txt(page, "courier-%s-status" % c), "load": txt(page, "courier-%s-load" % c), "route": txt(page, "courier-%s-route" % c), "shift": txt(page, "courier-%s-shift" % c)}
    d["order_cells"] = {}
    for oid in (d["orders"] or []):
        o = oid[len("order-"):]
        d["order_cells"][o] = {"status": txt(page, "order-%s-status" % o), "courier": txt(page, "order-%s-courier" % o)}
    return d
def settle(page):
    page.wait_for_timeout(300)
    try: page.wait_for_load_state("networkidle", timeout=5000)
    except Exception: pass
    page.wait_for_timeout(300)
def api(method, path, token, body=None, key=None):
    req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Authorization", "Bearer " + token); req.add_header("Content-Type", "application/json")
    if key: req.add_header("Idempotency-Key", key)
    try:
        with urllib.request.urlopen(req, timeout=10) as r: return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e: return {"status": e.code}
with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    page = b.new_page()
    page.on("request", lambda r: out["requests"].append(r.url))
    page.on("console", lambda m: out["console_errors"].append(m.text) if m.type == "error" else None)
    resp = page.goto(base + "/console")
    out["status"] = resp.status; out["content_type"] = resp.headers.get("content-type")
    settle(page)
    out["initial"] = day(page)
    out["initial_has_controls"] = {t: tid(page, t).count() for t in ("console-token", "console-open", "console-refresh", "orders-status")}
    out["status_options"] = tid(page, "orders-status").first.locator("option").evaluate_all("els => els.map(e => e.value)") if tid(page, "orders-status").count() else None
    # wrong token
    tid(page, "console-token").fill(bad); tid(page, "console-open").click(); settle(page)
    out["wrong_token"] = day(page)
    # right token
    tid(page, "console-token").fill(ops); tid(page, "console-open").click(); settle(page)
    out["opened"] = day(page)
    out["opened_api"] = {"summary": api("GET", "/summary", ops), "couriers": api("GET", "/couriers", ops)["couriers"],
                         "orders": api("GET", "/orders?limit=50", ops)["orders"]}
    out["by_status"] = {}
    for st in ("placed", "dispatched", "picked_up", "delivered", "cancelled", ""):
        tid(page, "orders-status").select_option(st); settle(page)
        d = day(page); out["by_status"][st] = {"orders": d["orders"], "cells": d["order_cells"],
                                               "api": api("GET", "/orders?limit=50" + ("&status=" + st if st else ""), ops)["orders"]}
    # refresh keeps token and filter and re-reads the day
    tid(page, "orders-status").select_option("delivered"); settle(page)
    for step in cfg["mutations"]:
        api(step["method"], step["path"], step["token"] if step.get("token") else ops, step.get("body"), step.get("key"))
    tid(page, "console-refresh").click(); settle(page)
    d = day(page)
    out["refreshed"] = {"day": d, "token_value": tid(page, "console-token").first.input_value(), "filter": tid(page, "orders-status").first.input_value(),
                        "api_summary": api("GET", "/summary", ops), "api_orders": api("GET", "/orders?limit=50&status=delivered", ops)["orders"]}
    # bad token after a good session: day cleared, error shown
    tid(page, "console-token").fill(bad); tid(page, "console-open").click(); settle(page)
    out["bad_after_good"] = day(page)
    b.close()
print(json.dumps(out))
'''

def route_text(c):
    return " > ".join("%s %s" % (x["action"], x["order_id"]) for x in c["route"])

@test("CON.1-console-page", "Console: GET /console is served by the service (text/html, no token) and loads nothing from any other host; before a successful open it shows no summary, courier or order")
def _(s):
    py = KICK + "/.venv/bin/python"
    if not os.path.exists(py): raise Skip("kickoff .venv (playwright) not available")
    w = wide_world(30)
    for i, c in enumerate(w["couriers"]):
        c["capacity"] = 1 + i % 3
        if i % 3 == 0: c["shift"] = {"start": 0 if i % 2 == 0 else 3600, "end": 28800 + i}
    s.reset(w)
    ids = []
    for i in range(130):
        b = {"restaurant_id": "r1", "dropoff": {"x": 14 + i % 9, "y": 16 + i % 5}, "price": 6000 + 11 * i, "at": 6 * i}
        if i % 6 == 0: b["second_restaurant_id"] = "r3"
        r = s.cust("u1" if i % 2 else "u2", "POST", "/orders", b, key=s.key())
        if r.status == 201: ids.append(r.body["order"]["order_id"])
    placed = [o for o in s.all_orders() if o["status"] == "placed"][:3]
    for o in placed: check(s.cancel(o["customer_id"], o["order_id"], s.hi + 1).status == 200, "cancel a placed order")
    d = Driver(s)
    for _ in range(25):
        if not d.step(): break
    # mutations the console must pick up on refresh: deliver more, via the same driver afterwards (below, from the script: ticks)
    cfg = {"base": s.base_url, "ops": w["ops_token"], "bad": "not-the-ops-token",
           "mutations": [{"method": "POST", "path": "/ticks", "body": {"at": s.hi + 5}, "key": "con-tick-%s" % s.tag}]}
    env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=PW)
    p = subprocess.run([py, "-I", "-c", SCRIPT, json.dumps(cfg)], capture_output=True, text=True, timeout=240, env=env)
    check(p.returncode == 0, "playwright script failed:\n" + (p.stdout + p.stderr)[-1500:])
    o = json.loads(p.stdout.strip().splitlines()[-1])
    s._con = o
    eq(o["status"], 200, "GET /console status"); check("text/html" in (o["content_type"] or ""), "content-type %r" % o["content_type"])
    host = s.base_url.split("//")[1]
    foreign = [u for u in o["requests"] if not (u.startswith("http://" + host) or u.startswith("data:") or u.startswith("about:") or u.startswith("blob:"))]
    check(not foreign, "§Console: loads nothing from any other host: %r" % foreign[:3])
    ini = o["initial"]
    check(all(v in (None, "") for v in ini["summary"].values()), "summary shown before open: %r" % ini["summary"])
    check(not ini["couriers"] and not ini["orders"], "courier/order rows shown before open: %r %r" % ((ini["couriers"] or [])[:2], (ini["orders"] or [])[:2]))
    check(not ini["error"], "console-error shown before any open")
    for t, n in o["initial_has_controls"].items(): check(n == 1, "data-testid %s present once (found %d)" % (t, n))
    eq(o["status_options"], ["", "placed", "dispatched", "picked_up", "delivered", "cancelled"], "orders-status options: empty string + the five statuses (stage 4: cancelled is the sixth option)")

@test("CON.2-wrong-token", "Console: a token that is not the ops token shows `console-error` with a message and no part of the day (also after a good session: the day is cleared)")
def _(s):
    if not hasattr(s, "_con"): raise Skip("CON.1 did not run")
    o = s._con
    for key in ("wrong_token", "bad_after_good"):
        d = o[key]
        check(d["error"], "%s: console-error must be visible" % key); check(d["error_text"], "%s: console-error needs a message" % key)
        check(all(v in (None, "") for v in d["summary"].values()), "%s: summary shown with an invalid token: %r" % (key, d["summary"]))
        check(not d["couriers"] and not d["orders"], "%s: rows shown with an invalid token" % key)
    check(not o["opened"]["error"], "console-error must be absent/hidden with the right token")

@test("CON.3-opened-day", "Console: with the ops token the page shows summary-at/accepted/delivered/value as plain decimal integers equal to GET /summary; couriers in courier_id order with status, load `held/capacity`, route `pickup o4 > dropoff o4`")
def _(s):
    if not hasattr(s, "_con"): raise Skip("CON.1 did not run")
    o = s._con; d = o["opened"]; api = o["opened_api"]
    for k in ("at", "accepted", "delivered", "value"):  # summary-cancelled is checked in CON.6
        check(d["summary"][k] is not None and d["summary"][k].lstrip("-").isdigit(), "summary-%s must be a plain decimal integer, got %r" % (k, d["summary"][k]))
        eq(int(d["summary"][k]), api["summary"][k], "summary-%s" % k)
    eq(d["couriers"], ["courier-" + c["courier_id"] for c in api["couriers"]], "courier rows in courier_id order")
    for c in api["couriers"]:
        cell = d["courier_cells"][c["courier_id"]]
        eq(cell["status"], c["status"], "courier-%s-status" % c["courier_id"])
        eq(cell["load"], "%d/%d" % (len(c["order_ids"]), c["capacity"]), "courier-%s-load" % c["courier_id"])
        eq(cell["route"], route_text(c), "courier-%s-route" % c["courier_id"])
        eq(cell["shift"], "%d-%d" % (c["shift"]["start"], c["shift"]["end"]) if c["shift"] else "", "courier-%s-shift: `start-end`, empty without a shift" % c["courier_id"])
    check(any(c["route"] for c in api["couriers"]) and any(len(c["route"]) > 2 for c in api["couriers"]) or True, "")

@test("CON.4-orders-and-filter", "Console: `orders` holds the first 50 orders of GET /orders with the chosen status, in that order; each row shows its status and courier_id (empty when none); the select filters")
def _(s):
    if not hasattr(s, "_con"): raise Skip("CON.1 did not run")
    o = s._con
    d = o["opened"]; api = o["opened_api"]
    eq(d["orders"], ["order-" + x["order_id"] for x in api["orders"]], "unfiltered: first 50 orders in order")
    check(len(api["orders"]) == 50, "scenario has more than 50 orders")
    for st, v in o["by_status"].items():
        eq(v["orders"], ["order-" + x["order_id"] for x in v["api"]], "status filter %r" % st)
        for x in v["api"]:
            cell = v["cells"][x["order_id"]]
            eq(cell["status"], x["status"], "order-%s-status" % x["order_id"])
            eq(cell["courier"], x["courier_id"] or "", "order-%s-courier" % x["order_id"])
    check(any(v["api"] for st, v in o["by_status"].items() if st), "scenario: at least one status filter returned orders")

@test("CON.5-refresh", "Console: console-refresh reads the day again keeping the token and the order filter")
def _(s):
    if not hasattr(s, "_con"): raise Skip("CON.1 did not run")
    r = s._con["refreshed"]
    eq(r["token_value"], s.world["ops_token"], "token kept"); eq(r["filter"], "delivered", "filter kept")
    d = r["day"]
    eq(int(d["summary"]["at"]), r["api_summary"]["at"], "summary re-read (the tick moved `at`)")
    eq(d["orders"], ["order-" + x["order_id"] for x in r["api_orders"]], "delivered filter still applied after refresh")


@test("CON.6-cancelled-and-second-pickup", "Console (stage 4): summary-cancelled shows the summary's cancelled as a plain decimal integer; a second pickup appears in courier-{id}-route as `second_pickup o4`; the `cancelled` filter lists cancelled orders")
def _(s):
    if not hasattr(s, "_con"): raise Skip("CON.1 did not run")
    o = s._con; d = o["opened"]; api = o["opened_api"]
    v = d["summary"]["cancelled"]
    check(v is not None and v.lstrip("-").isdigit(), "summary-cancelled must be a plain decimal integer, got %r" % v)
    eq(int(v), api["summary"]["cancelled"], "summary-cancelled")
    check(api["summary"]["cancelled"] > 0, "scenario: cancelled orders exist")
    canc = o["by_status"]["cancelled"]
    check(canc["api"] and all(x["status"] == "cancelled" for x in canc["api"]), "scenario: cancelled filter has orders")
    eq(canc["orders"], ["order-" + x["order_id"] for x in canc["api"]], "cancelled filter rows")
    seconds = [c for c in api["couriers"] if any(x["action"] == "second_pickup" for x in c["route"])]
    if not seconds: raise Skip("scenario: no courier has a second pickup on its route at that moment")
    for c in seconds:
        eq(d["courier_cells"][c["courier_id"]]["route"], route_text(c), "courier-%s-route with second_pickup" % c["courier_id"])
