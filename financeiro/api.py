from __future__ import annotations

import json
import os
import sqlite3
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from .services import FinanceError, FinanceService, NotFoundError


def json_response(handler: BaseHTTPRequestHandler, status: int, payload: Any) -> None:
    body = json.dumps(payload, ensure_ascii=True, indent=2).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


class FinanceHandler(BaseHTTPRequestHandler):
    service: FinanceService
    api_key: str | None = None

    def log_message(self, format: str, *args: Any) -> None:
        if os.getenv("FINANCE_API_LOG", "1") != "0":
            super().log_message(format, *args)

    def _auth_ok(self) -> bool:
        if self.path == "/health" or not self.api_key:
            return True
        return self.headers.get("X-API-Key") == self.api_key

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length == 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise FinanceError("JSON invalido") from exc

    def _query(self) -> dict[str, str]:
        parsed = urlparse(self.path)
        return {key: values[-1] for key, values in parse_qs(parsed.query).items() if values}

    def _parts(self) -> list[str]:
        return [part for part in urlparse(self.path).path.split("/") if part]

    def _handle(self, method: str) -> None:
        if not self._auth_ok():
            json_response(self, HTTPStatus.UNAUTHORIZED, {"error": "API key invalida ou ausente"})
            return

        try:
            parts = self._parts()
            query = self._query()
            payload = self._read_json() if method in {"POST", "PUT", "PATCH"} else {}

            if method == "GET" and parts == ["health"]:
                json_response(self, HTTPStatus.OK, {"status": "ok"})
                return

            if method == "POST" and parts == ["seed"]:
                json_response(self, HTTPStatus.CREATED, self.service.seed())
                return

            if parts == ["accounts"] and method == "GET":
                json_response(self, HTTPStatus.OK, self.service.list_accounts())
                return
            if parts == ["accounts"] and method == "POST":
                json_response(self, HTTPStatus.CREATED, self.service.create_account(payload))
                return
            if len(parts) == 2 and parts[0] == "accounts" and method == "GET":
                json_response(self, HTTPStatus.OK, self.service.get_account(int(parts[1])))
                return
            if len(parts) == 2 and parts[0] == "accounts" and method in {"PUT", "PATCH"}:
                json_response(self, HTTPStatus.OK, self.service.update_account(int(parts[1]), payload))
                return
            if len(parts) == 2 and parts[0] == "accounts" and method == "DELETE":
                json_response(self, HTTPStatus.OK, self.service.delete_account(int(parts[1])))
                return

            if parts == ["categories"] and method == "GET":
                json_response(self, HTTPStatus.OK, self.service.list_categories(query.get("type")))
                return
            if parts == ["categories"] and method == "POST":
                json_response(self, HTTPStatus.CREATED, self.service.create_category(payload))
                return
            if len(parts) == 2 and parts[0] == "categories" and method == "GET":
                json_response(self, HTTPStatus.OK, self.service.get_category(int(parts[1])))
                return
            if len(parts) == 2 and parts[0] == "categories" and method in {"PUT", "PATCH"}:
                json_response(self, HTTPStatus.OK, self.service.update_category(int(parts[1]), payload))
                return
            if len(parts) == 2 and parts[0] == "categories" and method == "DELETE":
                json_response(self, HTTPStatus.OK, self.service.delete_category(int(parts[1])))
                return

            if parts == ["transactions"] and method == "GET":
                json_response(self, HTTPStatus.OK, self.service.list_transactions(query))
                return
            if parts == ["transactions"] and method == "POST":
                json_response(self, HTTPStatus.CREATED, self.service.create_transaction(payload))
                return
            if len(parts) == 2 and parts[0] == "transactions" and method == "GET":
                json_response(self, HTTPStatus.OK, self.service.get_transaction(int(parts[1])))
                return
            if len(parts) == 2 and parts[0] == "transactions" and method in {"PUT", "PATCH"}:
                json_response(self, HTTPStatus.OK, self.service.update_transaction(int(parts[1]), payload))
                return
            if len(parts) == 2 and parts[0] == "transactions" and method == "DELETE":
                json_response(self, HTTPStatus.OK, self.service.delete_transaction(int(parts[1])))
                return

            if parts == ["budgets"] and method == "GET":
                json_response(self, HTTPStatus.OK, self.service.list_budgets(query.get("month")))
                return
            if parts == ["budgets"] and method == "POST":
                json_response(self, HTTPStatus.CREATED, self.service.create_budget(payload))
                return
            if len(parts) == 2 and parts[0] == "budgets" and method == "GET":
                json_response(self, HTTPStatus.OK, self.service.get_budget(int(parts[1])))
                return
            if len(parts) == 2 and parts[0] == "budgets" and method in {"PUT", "PATCH"}:
                json_response(self, HTTPStatus.OK, self.service.update_budget(int(parts[1]), payload))
                return
            if len(parts) == 2 and parts[0] == "budgets" and method == "DELETE":
                json_response(self, HTTPStatus.OK, self.service.delete_budget(int(parts[1])))
                return

            if parts == ["reports", "summary"] and method == "GET":
                json_response(self, HTTPStatus.OK, self.service.summary(query))
                return
            if parts == ["reports", "cashflow"] and method == "GET":
                month = query.get("month")
                if not month:
                    raise FinanceError("Informe month=YYYY-MM")
                json_response(self, HTTPStatus.OK, self.service.cashflow(month))
                return
            if parts == ["reports", "budgets"] and method == "GET":
                month = query.get("month")
                if not month:
                    raise FinanceError("Informe month=YYYY-MM")
                json_response(self, HTTPStatus.OK, self.service.budget_report(month))
                return

            json_response(self, HTTPStatus.NOT_FOUND, {"error": "Rota nao encontrada"})
        except NotFoundError as exc:
            json_response(self, HTTPStatus.NOT_FOUND, {"error": str(exc)})
        except FinanceError as exc:
            json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except sqlite3.IntegrityError as exc:
            json_response(self, HTTPStatus.BAD_REQUEST, {"error": "Violacao de integridade", "detail": str(exc)})
        except Exception as exc:
            json_response(self, HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Erro interno", "detail": str(exc)})

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def do_PUT(self) -> None:
        self._handle("PUT")

    def do_PATCH(self) -> None:
        self._handle("PATCH")

    def do_DELETE(self) -> None:
        self._handle("DELETE")


def create_server(host: str, port: int, db_path: str, api_key: str | None = None) -> ThreadingHTTPServer:
    handler_cls = type("ConfiguredFinanceHandler", (FinanceHandler,), {})
    handler_cls.service = FinanceService(db_path)
    handler_cls.api_key = api_key
    return ThreadingHTTPServer((host, port), handler_cls)


def serve(host: str, port: int, db_path: str, api_key: str | None = None) -> None:
    server = create_server(host, port, db_path, api_key)
    print(f"API financeira em http://{host}:{port}")
    print(f"Banco de dados: {db_path}")
    if api_key:
        print("Autenticacao ativa: envie o header X-API-Key")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando servidor...")
    finally:
        server.server_close()
