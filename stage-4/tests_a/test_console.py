"""Console (stage 2): every named data-testid against the API, the required states, nothing from another host.
Needs Playwright (the kickoff .venv has it): PLAYWRIGHT_BROWSERS_PATH=/home/guy/.cache/ms-playwright
  /home/guy/src/tlv-buildathon-2026/.venv/bin/python -m unittest tests_a.test_console
SHOTS_DIR=<dir> also writes the design screenshots (phone 390 px and desktop 1280 px, every state)."""
import json
import os
import random
import unittest

from .helpers import Svc

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # python3.12 without Playwright: skipped, run with the kickoff .venv
    sync_playwright = None

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/home/guy/.cache/ms-playwright")


def seed(s, n_orders=64):
    """A demonstrable day: 6 restaurants, 9 couriers of capacity 1-4, 64 orders, some picked up and delivered."""
    rnd = random.Random(3)
    rests = [{"restaurant_id": f"r{i}", "location": {"x": 40 + 60 * i, "y": 50 + 45 * (i % 3)}, "prep_seconds": 300}
             for i in range(6)]
    cours = [{"courier_id": f"c{i}", "location": {"x": 40 + 35 * i, "y": 60 + 20 * (i % 4)}, "token": f"k{i}",
              "capacity": 1 + i % 4} for i in range(1, 10)]
    for i, c in enumerate(cours):  # stage 3: some couriers work shifts (one already over at the day's end)
        if i % 3 == 1:
            c["shift"] = {"start": 0, "end": 28800}
        elif i == 5:
            c["shift"] = {"start": 0, "end": 1800}
    body = {"restaurants": rests, "couriers": cours,
            "customers": [{"customer_id": f"u{i}", "token": f"t{i}"} for i in range(5)], "ops_token": "ops-secret"}
    assert s.req("POST", "/_test/reset", body)[0] == 204
    at = 0
    for n in range(n_orders):
        at += 45
        r = rests[n % 6]["location"]
        s.req("POST", "/orders", {"restaurant_id": f"r{n % 6}",
                                  "dropoff": {"x": min(399, r["x"] + rnd.randrange(-30, 31) % 400),
                                              "y": min(399, max(0, r["y"] + rnd.randrange(-30, 31)))},
                                  "price": rnd.randrange(2000, 20000), "at": at}, token=f"t{n % 5}", key=f"o{n}")
        if n % 8 == 7:  # couriers report their first stop when they can
            for c in json.loads(json.dumps(s.req("GET", "/couriers", token="ops-secret")[1]))["couriers"]:
                if not c["route"]:
                    continue
                stop = c["route"][0]
                o = s.req("GET", "/orders/" + stop["order_id"], token="ops-secret")[1]
                ev = "picked_up" if stop["action"] == "pickup" else "delivered"
                if ev == "picked_up" and o["ready_at"] > at:
                    continue
                s.req("POST", f"/couriers/{c['courier_id']}/reports", {"event": ev, "order_id": stop["order_id"],
                                                                         "at": at}, token="k" + c["courier_id"][1:],
                      key=f"rep{n}-{c['courier_id']}")
    # stage 4: two-restaurant orders (a second_pickup stop on some route) and a cancelled scheduled order
    for n, (r1, r2) in enumerate(((0, 1), (2, 3), (4, 5))):
        at += 30
        s.req("POST", "/orders", {"restaurant_id": f"r{r1}", "second_restaurant_id": f"r{r2}",
                                  "dropoff": {"x": rests[r1]["location"]["x"] + 10, "y": rests[r1]["location"]["y"]},
                                  "price": 30000, "at": at}, token="t1", key=f"two{n}")
    at += 30
    st, r = s.req("POST", "/orders", {"restaurant_id": "r0", "dropoff": {"x": 50, "y": 60}, "price": 9000, "at": at,
                                      "scheduled_for": at + 20000}, token="t2", key="sched")
    if st == 201:
        s.req("POST", f"/orders/{r['order']['order_id']}/cancel", {"at": at + 30}, token="t2", key="cancel-sched")
    return "ops-secret"


@unittest.skipIf(sync_playwright is None, "Playwright not installed for this interpreter")
class Console(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Svc()
        cls.ops = seed(cls.s)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        cls.shots = os.environ.get("SHOTS_DIR")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.s.close()

    def page(self, width=1280, height=900):
        ctx = self.browser.new_context(viewport={"width": width, "height": height})
        p = ctx.new_page()
        self.foreign = []
        base = f"http://127.0.0.1:{self.s.port}"
        p.on("request", lambda r: None if r.url.startswith(base) else self.foreign.append(r.url))
        p.goto(base + "/console")
        return p

    def shot(self, p, name):
        if self.shots:
            os.makedirs(self.shots, exist_ok=True)
            p.screenshot(path=os.path.join(self.shots, name + ".png"), full_page=True)

    def tid(self, p, t):
        return p.locator(f'[data-testid="{t}"]')

    def open(self, p, token):
        self.tid(p, "console-token").fill(token)
        self.tid(p, "console-open").click()
        p.wait_for_function("document.getElementById('open').disabled === false")

    def assert_day_matches(self, p, status=""):
        api = lambda path: self.s.req("GET", path, token=self.ops)[1]  # noqa: E731
        s = api("/summary")
        for f in ("at", "accepted", "delivered", "cancelled", "value"):
            self.assertEqual(self.tid(p, f"summary-{f}").inner_text(), str(s[f]))
        couriers = api("/couriers")["couriers"]
        rows = p.locator('[data-testid="couriers"] > *')
        self.assertEqual(rows.count(), len(couriers))
        for i, c in enumerate(couriers):
            cid = c["courier_id"]
            self.assertEqual(rows.nth(i).get_attribute("data-testid"), f"courier-{cid}")
            self.assertEqual(self.tid(p, f"courier-{cid}-status").inner_text(), c["status"])
            self.assertEqual(self.tid(p, f"courier-{cid}-load").inner_text(), f"{len(c['order_ids'])}/{c['capacity']}")
            sh = c["shift"]
            for got in (self.tid(p, f"courier-{cid}-shift").text_content(),
                        self.tid(p, f"courier-{cid}-shift").inner_text()):  # rendered text too: no CSS-generated text
                self.assertEqual(got, f"{sh['start']}-{sh['end']}" if sh else "")
            self.assertEqual(self.tid(p, f"courier-{cid}-route").text_content(),
                             " > ".join(f"{st['action']} {st['order_id']}" for st in c["route"]))
        orders = api("/orders?limit=50" + (f"&status={status}" if status else ""))["orders"]
        rows = p.locator('[data-testid="orders"] > *')
        self.assertEqual(rows.count(), len(orders))
        for i, o in enumerate(orders):
            oid = o["order_id"]
            self.assertEqual(rows.nth(i).get_attribute("data-testid"), f"order-{oid}")
            self.assertEqual(self.tid(p, f"order-{oid}-status").inner_text(), o["status"])
            self.assertEqual(self.tid(p, f"order-{oid}-courier").text_content(), o["courier_id"] or "")
        self.assertFalse(self.tid(p, "console-error").is_visible())

    def assert_no_day(self, p):
        self.assertEqual(self.tid(p, "summary-at").count(), 0)
        self.assertEqual(p.locator('[data-testid^="courier-"]').count(), 0)
        self.assertEqual(p.locator('[data-testid^="order-"]').count(), 0)

    def test_states(self):
        for width, label in ((1280, "desktop"), (390, "phone")):
            with self.subTest(width=width):
                p = self.page(width, 900 if width > 400 else 844)
                # locked: nothing of the day before a successful open
                self.assert_no_day(p)
                self.assertFalse(self.tid(p, "console-error").is_visible())
                self.assertEqual(self.tid(p, "orders-status").locator("option").evaluate_all(
                    "os => os.map(o => o.value)"), ["", "placed", "dispatched", "picked_up", "delivered", "cancelled"])
                self.shot(p, f"{label}-1-locked")
                # error: a wrong token, a customer token, a courier token
                for bad in ("nope", "t1", "k1"):
                    self.open(p, bad)
                    self.assertTrue(self.tid(p, "console-error").is_visible())
                    self.assertTrue(self.tid(p, "console-error").inner_text().strip())
                    self.assert_no_day(p)
                self.shot(p, f"{label}-2-error")
                # opened
                self.open(p, self.ops)
                self.assert_day_matches(p)
                self.shot(p, f"{label}-3-opened")
                # filtered, including a status with no orders yet
                for st in ("placed", "dispatched", "picked_up", "delivered", "cancelled", ""):
                    self.tid(p, "orders-status").select_option(st)
                    p.wait_for_function("document.getElementById('open').disabled === false")
                    p.wait_for_timeout(50)
                    self.assert_day_matches(p, st)
                    if st == "delivered":
                        self.shot(p, f"{label}-4-filtered")
                # an error after a good open clears the day
                self.open(p, "nope")
                self.assertTrue(self.tid(p, "console-error").is_visible())
                self.assert_no_day(p)
                self.assertEqual(self.foreign, [])

    def test_refresh_keeps_token_and_filter(self):
        p = self.page()
        self.open(p, self.ops)
        self.tid(p, "orders-status").select_option("placed")
        p.wait_for_function("document.getElementById('open').disabled === false")
        at = self.s.req("GET", "/summary", token=self.ops)[1]["at"]
        self.s.req("POST", "/ticks", {"at": at + 60}, token=self.ops, key=f"refresh-{at}")
        self.tid(p, "console-refresh").click()
        p.wait_for_function("document.getElementById('open').disabled === false")
        p.wait_for_timeout(50)
        self.assertEqual(self.tid(p, "console-token").input_value(), self.ops)
        self.assertEqual(self.tid(p, "orders-status").input_value(), "placed")
        self.assert_day_matches(p, "placed")
        self.assertEqual(self.tid(p, "summary-at").inner_text(), str(at + 60))

    def test_served_html(self):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.s.port)
        c.request("GET", "/console")
        r = c.getresponse()
        body = r.read().decode()
        self.assertEqual(r.status, 200)
        self.assertTrue(r.getheader("Content-Type").startswith("text/html"))
        for needle in ("http://", "https://", "//cdn", "<link", "src="):
            self.assertNotIn(needle, body)


if __name__ == "__main__":
    unittest.main()
