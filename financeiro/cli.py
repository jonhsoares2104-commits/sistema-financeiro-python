from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .api import serve
from .db import init_db
from .services import FinanceService, today_iso


DEFAULT_DB = "financeiro.db"


def print_json(payload) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sistema financeiro Python")
    parser.add_argument("--db", default=os.getenv("FINANCE_DB", DEFAULT_DB), help="Caminho do banco SQLite")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Cria/atualiza o banco SQLite")
    sub.add_parser("seed", help="Cria dados de exemplo")

    serve_parser = sub.add_parser("serve", help="Sobe a API REST")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.add_argument("--api-key", default=os.getenv("FINANCE_API_KEY"))

    report_parser = sub.add_parser("summary", help="Mostra resumo financeiro")
    report_parser.add_argument("--from", dest="date_from")
    report_parser.add_argument("--to", dest="date_to")

    cashflow_parser = sub.add_parser("cashflow", help="Mostra fluxo de caixa mensal")
    cashflow_parser.add_argument("--month", default=today_iso()[:7])

    budgets_parser = sub.add_parser("budgets", help="Mostra acompanhamento de orcamentos")
    budgets_parser.add_argument("--month", default=today_iso()[:7])
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    db_path = Path(args.db)

    if args.command == "init":
        init_db(db_path)
        print_json({"status": "ok", "db": str(db_path)})
        return 0

    service = FinanceService(db_path)

    if args.command == "seed":
        print_json(service.seed())
        return 0

    if args.command == "serve":
        serve(args.host, args.port, str(db_path), args.api_key)
        return 0

    if args.command == "summary":
        filters = {}
        if args.date_from:
            filters["from"] = args.date_from
        if args.date_to:
            filters["to"] = args.date_to
        print_json(service.summary(filters))
        return 0

    if args.command == "cashflow":
        print_json(service.cashflow(args.month))
        return 0

    if args.command == "budgets":
        print_json(service.budget_report(args.month))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
