"""Reading the past over the stage-4 event history (history.py): every kind of event, list order, R19."""
import types
import unittest

from app import history


def order(oid, placed, pb, price=9000, cust="u1", **kw):
    o = {"order_id": oid, "customer_id": cust, "restaurant_id": "r1", "dropoff": {"x": 1, "y": 2}, "price": price,
         "status": "placed", "placed_at": placed, "ready_at": placed + 300, "promised_by": pb, "courier_id": None,
         "dispatched_at": None, "picked_up_at": None, "delivered_at": None, "scheduled_for": None,
         "cancelled_at": None, "second_restaurant_id": None, "second_ready_at": None, "second_picked_up_at": None}
    o.update(kw)
    return o


def state():
    orders = {
        # o1: dispatched to c1, sent back by an offline at 300, dispatched to c2 at 360, picked up 500, delivered 900
        "o1": order("o1", 100, 1000, status="delivered", courier_id="c2", dispatched_at=360, picked_up_at=500,
                    delivered_at=900),
        # o2: dispatched 150, picked up 400; its delivery at 800 was undone at 850 (event deleted)
        "o2": order("o2", 120, 600, status="picked_up", courier_id="c1", dispatched_at=150, picked_up_at=400),
        # o3: cancelled at 250
        "o3": order("o3", 130, 5000, price=5000, status="cancelled", cancelled_at=250),
        # o4: two restaurants, first pickup 600, second pickup reported late at 550 (appended after), not delivered
        "o4": order("o4", 140, 3000, status="picked_up", courier_id="c3", dispatched_at=200, picked_up_at=600,
                    second_restaurant_id="r2", second_ready_at=440, second_picked_up_at=550),
        # o5: placed at 2000 (after most reads)
        "o5": order("o5", 2000, 9000),
    }
    hist = {
        "o1": [[100, "placed", None], [200, "dispatched", "c1"], [300, "returned", None], [360, "dispatched", "c2"],
               [500, "picked_up", "c2"], [900, "delivered", "c2"]],
        "o2": [[120, "placed", None], [150, "dispatched", "c1"], [400, "picked_up", "c1"]],
        "o3": [[130, "placed", None], [250, "cancelled", None]],
        "o4": [[140, "placed", None], [200, "dispatched", "c3"], [600, "picked_up", "c3"],
               [550, "second_picked_up", "c3"]],
        "o5": [[2000, "placed", None]],
    }
    ledger = [{"order_id": "o1", "courier_id": "c2", "restaurant_id": "r1", "second_restaurant_id": None,
               "price": 9000, "restaurant": 6300, "second_restaurant": 0, "courier": 700, "platform": 2000}]
    return types.SimpleNamespace(orders=orders, history=hist, ledger=ledger, max_at=2000)


class OrderAsOf(unittest.TestCase):
    def view(self, oid, t):
        return history.order_as_of(state(), oid, t)

    def test_returned_and_redispatched(self):  # R19
        self.assertIsNone(self.view("o1", 99))
        self.assertEqual((self.view("o1", 100)["status"], self.view("o1", 100)["courier_id"]), ("placed", None))
        v = self.view("o1", 250)
        self.assertEqual((v["status"], v["courier_id"], v["dispatched_at"]), ("dispatched", "c1", 200))
        v = self.view("o1", 300)
        self.assertEqual((v["status"], v["courier_id"], v["dispatched_at"]), ("placed", None, None))
        v = self.view("o1", 400)
        self.assertEqual((v["status"], v["courier_id"], v["dispatched_at"]), ("dispatched", "c2", 360))
        v = self.view("o1", 899)
        self.assertEqual((v["status"], v["picked_up_at"], v["delivered_at"]), ("picked_up", 500, None))
        v = self.view("o1", 900)
        self.assertEqual((v["status"], v["delivered_at"], v["eta"]), ("delivered", 900, None))

    def test_undone_stop_never_made(self):
        for t in (800, 850, 2000):
            self.assertEqual(self.view("o2", t)["status"], "picked_up")
            self.assertIsNone(self.view("o2", t)["delivered_at"])

    def test_cancelled(self):
        self.assertEqual((self.view("o3", 249)["status"], self.view("o3", 249)["cancelled_at"]), ("placed", None))
        self.assertEqual((self.view("o3", 250)["status"], self.view("o3", 250)["cancelled_at"]), ("cancelled", 250))

    def test_two_restaurants_and_late_report(self):
        v = self.view("o4", 560)  # second pickup (late, at 550) made; first not yet → still dispatched
        self.assertEqual((v["status"], v["second_picked_up_at"], v["picked_up_at"]), ("dispatched", 550, None))
        v = self.view("o4", 600)
        self.assertEqual((v["status"], v["second_picked_up_at"], v["picked_up_at"]), ("picked_up", 550, 600))

    def test_unknown_and_shape(self):
        self.assertIsNone(history.order_as_of(state(), "nope", 500))
        v = self.view("o1", 2000)
        self.assertEqual(list(v)[-1], "eta")
        self.assertEqual(set(v), set(state().orders["o1"]) | {"eta"})


class SummaryAsOf(unittest.TestCase):
    def test_counts_value_totals(self):
        st = state()
        s = history.summary_as_of(st, 899)
        # accepted o1-o4; cancelled o3 (value 0); o2 undelivered and 899 <= 600 + 1800; nothing delivered yet
        self.assertEqual(s, {"at": 899, "accepted": 4, "delivered": 0, "cancelled": 1, "value": 0,
                             "restaurant_total": 0, "courier_total": 0, "platform_total": 0})
        s = history.summary_as_of(st, 900)
        self.assertEqual((s["delivered"], s["value"], s["restaurant_total"], s["courier_total"], s["platform_total"]),
                         (1, 9000, 6300, 700, 2000))
        s = history.summary_as_of(st, 2401)  # o2 past promised_by + 1800 and undelivered: −½ price
        self.assertEqual(s["value"], 9000 - 4500)
        self.assertEqual(s["accepted"], 5)
        self.assertEqual(history.summary_as_of(st, 249)["cancelled"], 0)

    def test_cancelled_later_valued_as_it_stood(self):
        st = state()
        st.orders["o3"]["promised_by"] = 100  # lost by 1901, cancelled at 2100
        st.history["o3"] = [[130, "placed", None], [2100, "cancelled", None]]
        self.assertEqual(history.summary_as_of(st, 2000)["value"], 9000 - 2500)
        self.assertEqual(history.summary_as_of(st, 2100)["value"], 9000)

    def test_late_delivery_value(self):
        st = state()
        st.history["o1"][-1] = [1900, "delivered", "c2"]  # 900 s late
        st.orders["o1"]["delivered_at"] = 1900
        self.assertEqual(history.summary_as_of(st, 2000)["value"], 9000 * 900 // 1800)
        st.history["o1"][-1] = [3000, "delivered", "c2"]  # more than 1,800 s late
        self.assertEqual(history.summary_as_of(st, 3000)["value"], -4500 - 4500)  # o2 lost too by then


if __name__ == "__main__":
    unittest.main()
