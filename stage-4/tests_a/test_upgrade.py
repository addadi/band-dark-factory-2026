"""upgrade.v3_to_v4: new fields, history, and the last_report record an undo after an upgrade relies on (R18)."""
import unittest

from app import upgrade


def o(oid, cid, status, disp=None, pick=None, dele=None, rest="r1", drop=(20, 10)):
    return {"order_id": oid, "customer_id": "u1", "restaurant_id": rest, "dropoff": {"x": drop[0], "y": drop[1]},
            "price": 9000, "status": status, "placed_at": 0, "ready_at": 300, "promised_by": 5000,
            "courier_id": cid, "dispatched_at": disp, "picked_up_at": pick, "delivered_at": dele,
            "scheduled_for": None}


def v3_state():
    rests = {"r1": {"restaurant_id": "r1", "location": {"x": 10, "y": 10}, "prep_seconds": 300},
             "r2": {"restaurant_id": "r2", "location": {"x": 50, "y": 10}, "prep_seconds": 300}}
    orders = {
        "o1": o("o1", "c1", "delivered", 100, 400, 900, drop=(20, 10)),      # c1: picked 400 at r1, delivered 900
        "o2": o("o2", "c1", "picked_up", 100, 400, None, drop=(40, 10)),     # on board since 400
        "o3": o("o3", "c1", "dispatched", 900, None, None, rest="r2"),       # dispatched in the delivery's response
        "o4": o("o4", None, "placed"),
    }
    couriers = {"c1": {"courier_id": "c1", "status": "to_dropoff", "location": {"x": 20, "y": 10},
                       "order_id": "o2", "delivered_count": 1, "capacity": 3, "order_ids": ["o2", "o3"],
                       "route": [{"order_id": "o2", "action": "dropoff"}, {"order_id": "o3", "action": "pickup"},
                                 {"order_id": "o3", "action": "dropoff"}],
                       "shift": None, "last_report_at": 900, "depart_at": 900, "depart_from": {"x": 20, "y": 10}},
                "c2": {"courier_id": "c2", "status": "idle", "location": {"x": 0, "y": 0}, "order_id": None,
                       "delivered_count": 0, "capacity": 1, "order_ids": [], "route": [], "shift": None,
                       "last_report_at": None, "depart_at": None, "depart_from": None}}
    ledger = [{"order_id": "o1", "courier_id": "c1", "restaurant_id": "r1", "price": 9000, "restaurant": 6300,
               "courier": 700, "platform": 2000}]
    return {"restaurants": rests, "couriers": couriers, "tokens": {}, "orders": orders, "order_seq": 4,
            "ledger": ledger, "max_at": 900, "policy": {}, "pay": {"o2": 50, "o3": 0},
            "traffic": [{"from": 0, "seconds_per_block": 20}]}


class V3ToV4(unittest.TestCase):
    def test_fields_and_history(self):
        s = upgrade.v3_to_v4(v3_state())
        for oid, od in s["orders"].items():
            for f in ("cancelled_at", "second_restaurant_id", "second_ready_at", "second_picked_up_at"):
                self.assertIsNone(od[f], (oid, f))
        self.assertEqual(s["ledger"][0]["second_restaurant_id"], None)
        self.assertEqual(s["ledger"][0]["second_restaurant"], 0)
        self.assertEqual(s["history"]["o1"], [[0, "placed", None], [100, "dispatched", "c1"],
                                              [400, "picked_up", "c1"], [900, "delivered", "c1"]])
        self.assertEqual(s["history"]["o4"], [[0, "placed", None]])
        self.assertIs(s["couriers"]["c1"]["offline"], False)
        self.assertIsNone(s["couriers"]["c2"]["last_report"])

    def test_last_report_delivered(self):
        lr = upgrade.v3_to_v4(v3_state())["couriers"]["c1"]["last_report"]
        self.assertEqual((lr["event"], lr["order_id"], lr["at"]), ("delivered", "o1", 900))
        # R18: where it was before = the stop of its previous report (pickups at r1, at 400)
        self.assertEqual((lr["prev_location"], lr["prev_last_report_at"]), ({"x": 10, "y": 10}, 400))
        # on board when it left r1: o1 and o2 -> each floor(10 * 10 blocks / 2)
        self.assertEqual(lr["pay"], {"o2": 50, "o1": 50})
        self.assertEqual(lr["index"], 0)  # o1 was dispatched first (100, "o1" < "o2")
        self.assertEqual(lr["ledger"]["order_id"], "o1")
        self.assertEqual(lr["dispatched_since"], ["o3"])  # dispatched at 900, in the delivery's response

    def test_last_report_single_pickup_r18(self):
        st = v3_state()
        st["orders"] = {"o9": o("o9", "c2", "picked_up", 50, 400, None)}
        st["couriers"]["c2"].update(order_ids=["o9"], route=[{"order_id": "o9", "action": "dropoff"}],
                                    location={"x": 10, "y": 10}, last_report_at=400)
        st["couriers"]["c1"].update(order_ids=[], route=[])
        st["ledger"] = []
        lr = upgrade.v3_to_v4(st)["couriers"]["c2"]["last_report"]
        # no earlier report: the undone stop itself; nothing on board before a pickup -> no pay
        self.assertEqual((lr["event"], lr["prev_location"], lr["prev_last_report_at"], lr["pay"]),
                         ("picked_up", {"x": 10, "y": 10}, None, {}))
        self.assertEqual((lr["index"], lr["ledger"], lr["dispatched_since"]), (None, None, []))


if __name__ == "__main__":
    unittest.main()
