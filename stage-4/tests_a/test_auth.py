"""§5 role table, every cell (R1 for courier ownership)."""
import unittest

from app.server import Fail, ROLES, authorize, authenticate, route


class FakeState:
    tokens = {"tc": ("customer", "u1"), "tk": ("courier", "c1"), "to": ("ops", "ops")}


# endpoint -> (args, {role: expected}) ; expected None = allowed, 403 = forbidden
CELLS = {
    "place_order": ((), {"customer": None, "courier": 403, "ops": 403}),
    "cancel": (("o000001",), {"customer": None, "courier": 403, "ops": 403}),
    "get_order": (("o000001",), {"customer": None, "courier": 403, "ops": None}),
    "list_orders": ((), {"customer": 403, "courier": 403, "ops": None}),
    "get_courier": (("c1",), {"customer": 403, "courier": None, "ops": None}),
    "list_couriers": ((), {"customer": 403, "courier": 403, "ops": None}),
    "report": (("c1",), {"customer": 403, "courier": None, "ops": 403}),
    "tick": ((), {"customer": 403, "courier": 403, "ops": None}),
    "summary": ((), {"customer": 403, "courier": 403, "ops": None}),
    "ledger": ((), {"customer": 403, "courier": 403, "ops": None}),
}
WHO = {"customer": ("customer", "u1"), "courier": ("courier", "c1"), "ops": ("ops", "ops")}


class RoleTable(unittest.TestCase):
    def test_every_cell(self):
        self.assertEqual(set(CELLS), set(ROLES))
        for name, (args, row) in CELLS.items():
            for role, expected in row.items():
                with self.subTest(name=name, role=role):
                    if expected is None:
                        authorize(name, WHO[role], args)
                    else:
                        with self.assertRaises(Fail) as cm:
                            authorize(name, WHO[role], args)
                        self.assertEqual((cm.exception.status, cm.exception.code), (403, "forbidden"))

    def test_courier_other_courier_is_403(self):  # R1, known or unknown id
        for name in ("get_courier", "report"):
            for other in ("c2", "nope"):
                with self.assertRaises(Fail) as cm:
                    authorize(name, ("courier", "c1"), (other,))
                self.assertEqual(cm.exception.status, 403)

    def test_tokens(self):
        st = FakeState()
        for header in (None, "", "Bearer", "Bearer ", "Basic tc", "tc", "Bearer nope", "Bearer  tc", "Bearer tc ",
                       "Bearer\ttc", "Bearertc", "Bearer TC", " Bearer tc"):
            with self.subTest(header=header):
                with self.assertRaises(Fail) as cm:
                    authenticate(st, header)
                self.assertEqual((cm.exception.status, cm.exception.code), (401, "unauthenticated"))
        self.assertEqual(authenticate(st, "Bearer tc"), ("customer", "u1"))
        self.assertEqual(authenticate(st, "bearer tk"), ("courier", "c1"))


class Routes(unittest.TestCase):
    def test_routes(self):
        cases = [
            ("GET", "/health", "health"), ("GET", "/orders", "list_orders"), ("GET", "/orders/x", "get_order"),
            ("GET", "/couriers/c1", "get_courier"), ("GET", "/couriers", "list_couriers"), ("GET", "/console", "console"),
            ("POST", "/couriers", None), ("POST", "/console", None),
            ("POST", "/orders/o1/cancel", "cancel"), ("GET", "/orders/o1/cancel", None), ("POST", "/orders//cancel", None), ("GET", "/summary", "summary"), ("GET", "/ledger", "ledger"),
            ("GET", "/_test/export", "export"), ("POST", "/orders", "place_order"),
            ("POST", "/couriers/c1/reports", "report"), ("POST", "/ticks", "tick"),
            ("POST", "/_test/reset", "reset"), ("POST", "/_test/import", "import"),
            ("GET", "/orders/", None), ("POST", "/orders/x", None), ("GET", "/ticks", None),
            ("DELETE", "/orders", None), ("GET", "/couriers/c1/reports", None), ("GET", "/nope", None),
        ]
        for m, p, name in cases:
            with self.subTest(m=m, p=p):
                self.assertEqual(route(m, p)[0], name)


if __name__ == "__main__":
    unittest.main()
