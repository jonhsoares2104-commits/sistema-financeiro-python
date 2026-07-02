from __future__ import annotations

import json
import tempfile
import unittest
from http.client import HTTPConnection
from threading import Thread

from financeiro.api import create_server
from financeiro.services import FinanceService, today_iso


class FinanceSmokeTest(unittest.TestCase):
    def test_service_seed_and_reports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            service = FinanceService(f"{tmp}/financeiro.db")
            result = service.seed()

            self.assertEqual(result["status"], "ok")
            summary = service.summary()
            self.assertGreater(summary["income"], 0)
            self.assertGreater(summary["expense"], 0)
            self.assertGreaterEqual(len(summary["accounts"]), 2)

            account = service.create_account({"name": "Reserva", "type": "savings", "opening_balance": 100})
            updated = service.update_account(account["id"], {"opening_balance": 150})
            self.assertEqual(updated["opening_balance"], 150)

            month = today_iso()[:7]
            cashflow = service.cashflow(month)
            self.assertEqual(cashflow["month"], month)
            self.assertIn("days", cashflow)

            budgets = service.budget_report(month)
            self.assertGreaterEqual(len(budgets["budgets"]), 1)

            deleted = service.delete_account(account["id"])
            self.assertEqual(deleted["status"], "deleted")

    def test_api_health_and_accounts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = f"{tmp}/financeiro.db"
            service = FinanceService(db_path)
            service.seed()

            server = create_server("127.0.0.1", 0, db_path)
            host, port = server.server_address
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                conn = HTTPConnection(host, port, timeout=5)
                conn.request("GET", "/health")
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read())["status"], "ok")

                conn.request("GET", "/accounts")
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                accounts = json.loads(response.read())
                self.assertGreaterEqual(len(accounts), 2)

                conn.request(
                    "PATCH",
                    "/accounts/1",
                    body=json.dumps({"name": "Conta Principal"}),
                    headers={"Content-Type": "application/json"},
                )
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                account = json.loads(response.read())
                self.assertEqual(account["name"], "Conta Principal")
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
