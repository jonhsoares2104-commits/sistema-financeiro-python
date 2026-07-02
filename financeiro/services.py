from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from .db import connect, init_db, row_to_dict, rows_to_dicts


ACCOUNT_TYPES = {"checking", "savings", "cash", "credit", "investment"}
CATEGORY_TYPES = {"income", "expense"}
TRANSACTION_TYPES = {"income", "expense", "transfer"}
MONTH_RE = re.compile(r"^\d{4}-\d{2}$")


class FinanceError(ValueError):
    """Erro de validacao ou regra de negocio."""


class NotFoundError(FinanceError):
    """Registro nao encontrado."""


def today_iso() -> str:
    return date.today().isoformat()


def require_fields(payload: dict[str, Any], fields: list[str]) -> None:
    missing = [field for field in fields if payload.get(field) in (None, "")]
    if missing:
        raise FinanceError(f"Campos obrigatorios ausentes: {', '.join(missing)}")


def as_money(value: Any, field: str = "amount") -> float:
    try:
        amount = float(value)
    except (TypeError, ValueError) as exc:
        raise FinanceError(f"{field} deve ser numerico") from exc
    if amount < 0:
        raise FinanceError(f"{field} nao pode ser negativo")
    return round(amount, 2)


def validate_date(value: str, field: str = "date") -> str:
    try:
        date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise FinanceError(f"{field} deve estar no formato YYYY-MM-DD") from exc
    return value


def validate_month(value: str) -> str:
    if not isinstance(value, str) or not MONTH_RE.match(value):
        raise FinanceError("month deve estar no formato YYYY-MM")
    return value


class FinanceService:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        init_db(self.db_path)

    def _audit(self, conn, action: str, entity: str, entity_id: int | None, payload: dict[str, Any]) -> None:
        conn.execute(
            "INSERT INTO audit_log(action, entity, entity_id, payload) VALUES (?, ?, ?, ?)",
            (action, entity, entity_id, json.dumps(payload, ensure_ascii=True, sort_keys=True)),
        )

    def create_account(self, payload: dict[str, Any]) -> dict[str, Any]:
        require_fields(payload, ["name", "type"])
        account_type = payload["type"]
        if account_type not in ACCOUNT_TYPES:
            raise FinanceError(f"type deve ser um de: {', '.join(sorted(ACCOUNT_TYPES))}")
        opening_balance = as_money(payload.get("opening_balance", 0), "opening_balance")
        currency = str(payload.get("currency", "BRL")).upper()[:3]
        with connect(self.db_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO accounts(name, type, currency, opening_balance, active)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    str(payload["name"]).strip(),
                    account_type,
                    currency,
                    opening_balance,
                    1 if payload.get("active", True) else 0,
                ),
            )
            account = self.get_account(cur.lastrowid, conn=conn)
            self._audit(conn, "create", "account", cur.lastrowid, payload)
            return account

    def list_accounts(self) -> list[dict[str, Any]]:
        with connect(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT a.*,
                       a.opening_balance
                       + COALESCE(SUM(CASE
                           WHEN t.type = 'income' THEN t.amount
                           WHEN t.type = 'expense' THEN -t.amount
                           ELSE 0
                         END), 0) AS balance
                FROM accounts a
                LEFT JOIN transactions t ON t.account_id = a.id
                GROUP BY a.id
                ORDER BY a.name
                """
            )
            return rows_to_dicts(rows)

    def get_account(self, account_id: int, conn=None) -> dict[str, Any]:
        owns_conn = conn is None
        conn = conn or connect(self.db_path)
        try:
            row = conn.execute(
                """
                SELECT a.*,
                       a.opening_balance
                       + COALESCE(SUM(CASE
                           WHEN t.type = 'income' THEN t.amount
                           WHEN t.type = 'expense' THEN -t.amount
                           ELSE 0
                         END), 0) AS balance
                FROM accounts a
                LEFT JOIN transactions t ON t.account_id = a.id
                WHERE a.id = ?
                GROUP BY a.id
                """,
                (account_id,),
            ).fetchone()
            account = row_to_dict(row)
            if not account:
                raise NotFoundError("Conta nao encontrada")
            return account
        finally:
            if owns_conn:
                conn.close()

    def update_account(self, account_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        current = self.get_account(account_id)
        account_type = payload.get("type", current["type"])
        if account_type not in ACCOUNT_TYPES:
            raise FinanceError(f"type deve ser um de: {', '.join(sorted(ACCOUNT_TYPES))}")
        name = str(payload.get("name", current["name"])).strip()
        if not name:
            raise FinanceError("name nao pode ficar vazio")
        opening_balance = as_money(payload.get("opening_balance", current["opening_balance"]), "opening_balance")
        currency = str(payload.get("currency", current["currency"])).upper()[:3]
        active = 1 if payload.get("active", bool(current["active"])) else 0
        with connect(self.db_path) as conn:
            conn.execute(
                """
                UPDATE accounts
                   SET name = ?, type = ?, currency = ?, opening_balance = ?, active = ?
                 WHERE id = ?
                """,
                (name, account_type, currency, opening_balance, active, account_id),
            )
            self._audit(conn, "update", "account", account_id, payload)
            return self.get_account(account_id, conn=conn)

    def delete_account(self, account_id: int) -> dict[str, Any]:
        self.get_account(account_id)
        with connect(self.db_path) as conn:
            conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
            self._audit(conn, "delete", "account", account_id, {})
        return {"status": "deleted", "id": account_id}

    def create_category(self, payload: dict[str, Any]) -> dict[str, Any]:
        require_fields(payload, ["name", "type"])
        category_type = payload["type"]
        if category_type not in CATEGORY_TYPES:
            raise FinanceError("type deve ser income ou expense")
        with connect(self.db_path) as conn:
            cur = conn.execute(
                "INSERT INTO categories(name, type, parent_id) VALUES (?, ?, ?)",
                (str(payload["name"]).strip(), category_type, payload.get("parent_id")),
            )
            category = self.get_category(cur.lastrowid, conn=conn)
            self._audit(conn, "create", "category", cur.lastrowid, payload)
            return category

    def list_categories(self, category_type: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM categories"
        params: list[Any] = []
        if category_type:
            if category_type not in CATEGORY_TYPES:
                raise FinanceError("type deve ser income ou expense")
            sql += " WHERE type = ?"
            params.append(category_type)
        sql += " ORDER BY type, name"
        with connect(self.db_path) as conn:
            return rows_to_dicts(conn.execute(sql, params))

    def get_category(self, category_id: int, conn=None) -> dict[str, Any]:
        owns_conn = conn is None
        conn = conn or connect(self.db_path)
        try:
            category = row_to_dict(conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone())
            if not category:
                raise NotFoundError("Categoria nao encontrada")
            return category
        finally:
            if owns_conn:
                conn.close()

    def update_category(self, category_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        current = self.get_category(category_id)
        category_type = payload.get("type", current["type"])
        if category_type not in CATEGORY_TYPES:
            raise FinanceError("type deve ser income ou expense")
        name = str(payload.get("name", current["name"])).strip()
        if not name:
            raise FinanceError("name nao pode ficar vazio")
        parent_id = payload["parent_id"] if "parent_id" in payload else current["parent_id"]
        if parent_id == category_id:
            raise FinanceError("parent_id nao pode apontar para a propria categoria")
        with connect(self.db_path) as conn:
            conn.execute(
                "UPDATE categories SET name = ?, type = ?, parent_id = ? WHERE id = ?",
                (name, category_type, parent_id, category_id),
            )
            self._audit(conn, "update", "category", category_id, payload)
            return self.get_category(category_id, conn=conn)

    def delete_category(self, category_id: int) -> dict[str, Any]:
        self.get_category(category_id)
        with connect(self.db_path) as conn:
            conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
            self._audit(conn, "delete", "category", category_id, {})
        return {"status": "deleted", "id": category_id}

    def create_transaction(self, payload: dict[str, Any]) -> dict[str, Any]:
        require_fields(payload, ["account_id", "type", "amount"])
        transaction_type = payload["type"]
        if transaction_type not in TRANSACTION_TYPES:
            raise FinanceError(f"type deve ser um de: {', '.join(sorted(TRANSACTION_TYPES))}")
        amount = as_money(payload["amount"])
        if amount <= 0:
            raise FinanceError("amount deve ser maior que zero")
        occurred_on = validate_date(payload.get("occurred_on", today_iso()), "occurred_on")
        with connect(self.db_path) as conn:
            if not row_to_dict(conn.execute("SELECT id FROM accounts WHERE id = ?", (payload["account_id"],)).fetchone()):
                raise NotFoundError("Conta nao encontrada")
            category_id = payload.get("category_id")
            if category_id is not None:
                category = row_to_dict(conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone())
                if not category:
                    raise NotFoundError("Categoria nao encontrada")
                if transaction_type in CATEGORY_TYPES and category["type"] != transaction_type:
                    raise FinanceError("Tipo da categoria deve bater com o tipo da transacao")
            cur = conn.execute(
                """
                INSERT INTO transactions(account_id, category_id, type, amount, description, occurred_on)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    int(payload["account_id"]),
                    category_id,
                    transaction_type,
                    amount,
                    str(payload.get("description", "")).strip(),
                    occurred_on,
                ),
            )
            transaction = self.get_transaction(cur.lastrowid, conn=conn)
            self._audit(conn, "create", "transaction", cur.lastrowid, payload)
            return transaction

    def list_transactions(self, filters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        filters = filters or {}
        clauses = []
        params: list[Any] = []
        if filters.get("from"):
            clauses.append("t.occurred_on >= ?")
            params.append(validate_date(filters["from"], "from"))
        if filters.get("to"):
            clauses.append("t.occurred_on <= ?")
            params.append(validate_date(filters["to"], "to"))
        if filters.get("type"):
            if filters["type"] not in TRANSACTION_TYPES:
                raise FinanceError("type invalido")
            clauses.append("t.type = ?")
            params.append(filters["type"])
        for key in ("account_id", "category_id"):
            if filters.get(key):
                clauses.append(f"t.{key} = ?")
                params.append(int(filters[key]))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with connect(self.db_path) as conn:
            rows = conn.execute(
                f"""
                SELECT t.*, a.name AS account_name, c.name AS category_name
                FROM transactions t
                JOIN accounts a ON a.id = t.account_id
                LEFT JOIN categories c ON c.id = t.category_id
                {where}
                ORDER BY t.occurred_on DESC, t.id DESC
                """,
                params,
            )
            return rows_to_dicts(rows)

    def get_transaction(self, transaction_id: int, conn=None) -> dict[str, Any]:
        owns_conn = conn is None
        conn = conn or connect(self.db_path)
        try:
            row = conn.execute(
                """
                SELECT t.*, a.name AS account_name, c.name AS category_name
                FROM transactions t
                JOIN accounts a ON a.id = t.account_id
                LEFT JOIN categories c ON c.id = t.category_id
                WHERE t.id = ?
                """,
                (transaction_id,),
            ).fetchone()
            transaction = row_to_dict(row)
            if not transaction:
                raise NotFoundError("Transacao nao encontrada")
            return transaction
        finally:
            if owns_conn:
                conn.close()

    def update_transaction(self, transaction_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        current = self.get_transaction(transaction_id)
        account_id = int(payload.get("account_id", current["account_id"]))
        transaction_type = payload.get("type", current["type"])
        if transaction_type not in TRANSACTION_TYPES:
            raise FinanceError(f"type deve ser um de: {', '.join(sorted(TRANSACTION_TYPES))}")
        amount = as_money(payload.get("amount", current["amount"]))
        if amount <= 0:
            raise FinanceError("amount deve ser maior que zero")
        occurred_on = validate_date(payload.get("occurred_on", current["occurred_on"]), "occurred_on")
        category_id = payload["category_id"] if "category_id" in payload else current["category_id"]
        description = str(payload.get("description", current["description"])).strip()

        with connect(self.db_path) as conn:
            if not row_to_dict(conn.execute("SELECT id FROM accounts WHERE id = ?", (account_id,)).fetchone()):
                raise NotFoundError("Conta nao encontrada")
            if category_id is not None:
                category = row_to_dict(conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone())
                if not category:
                    raise NotFoundError("Categoria nao encontrada")
                if transaction_type in CATEGORY_TYPES and category["type"] != transaction_type:
                    raise FinanceError("Tipo da categoria deve bater com o tipo da transacao")
            conn.execute(
                """
                UPDATE transactions
                   SET account_id = ?, category_id = ?, type = ?, amount = ?, description = ?, occurred_on = ?
                 WHERE id = ?
                """,
                (account_id, category_id, transaction_type, amount, description, occurred_on, transaction_id),
            )
            self._audit(conn, "update", "transaction", transaction_id, payload)
            return self.get_transaction(transaction_id, conn=conn)

    def delete_transaction(self, transaction_id: int) -> dict[str, Any]:
        self.get_transaction(transaction_id)
        with connect(self.db_path) as conn:
            conn.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))
            self._audit(conn, "delete", "transaction", transaction_id, {})
        return {"status": "deleted", "id": transaction_id}

    def create_budget(self, payload: dict[str, Any]) -> dict[str, Any]:
        require_fields(payload, ["category_id", "month", "limit_amount"])
        month = validate_month(payload["month"])
        limit_amount = as_money(payload["limit_amount"], "limit_amount")
        with connect(self.db_path) as conn:
            category = row_to_dict(conn.execute("SELECT * FROM categories WHERE id = ?", (payload["category_id"],)).fetchone())
            if not category:
                raise NotFoundError("Categoria nao encontrada")
            if category["type"] != "expense":
                raise FinanceError("Orcamento so pode ser criado para categoria de despesa")
            cur = conn.execute(
                """
                INSERT INTO budgets(category_id, month, limit_amount)
                VALUES (?, ?, ?)
                ON CONFLICT(category_id, month) DO UPDATE SET limit_amount = excluded.limit_amount
                """,
                (payload["category_id"], month, limit_amount),
            )
            budget_id = cur.lastrowid or conn.execute(
                "SELECT id FROM budgets WHERE category_id = ? AND month = ?",
                (payload["category_id"], month),
            ).fetchone()["id"]
            self._audit(conn, "upsert", "budget", budget_id, payload)
            return self.get_budget(budget_id, conn=conn)

    def list_budgets(self, month: str | None = None) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if month:
            clauses.append("b.month = ?")
            params.append(validate_month(month))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with connect(self.db_path) as conn:
            return rows_to_dicts(
                conn.execute(
                    f"""
                    SELECT b.*, c.name AS category_name
                    FROM budgets b
                    JOIN categories c ON c.id = b.category_id
                    {where}
                    ORDER BY b.month DESC, c.name
                    """,
                    params,
                )
            )

    def get_budget(self, budget_id: int, conn=None) -> dict[str, Any]:
        owns_conn = conn is None
        conn = conn or connect(self.db_path)
        try:
            budget = row_to_dict(
                conn.execute(
                    """
                    SELECT b.*, c.name AS category_name
                    FROM budgets b
                    JOIN categories c ON c.id = b.category_id
                    WHERE b.id = ?
                    """,
                    (budget_id,),
                ).fetchone()
            )
            if not budget:
                raise NotFoundError("Orcamento nao encontrado")
            return budget
        finally:
            if owns_conn:
                conn.close()

    def update_budget(self, budget_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        current = self.get_budget(budget_id)
        category_id = int(payload.get("category_id", current["category_id"]))
        month = validate_month(payload.get("month", current["month"]))
        limit_amount = as_money(payload.get("limit_amount", current["limit_amount"]), "limit_amount")
        with connect(self.db_path) as conn:
            category = row_to_dict(conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone())
            if not category:
                raise NotFoundError("Categoria nao encontrada")
            if category["type"] != "expense":
                raise FinanceError("Orcamento so pode ser criado para categoria de despesa")
            conn.execute(
                "UPDATE budgets SET category_id = ?, month = ?, limit_amount = ? WHERE id = ?",
                (category_id, month, limit_amount, budget_id),
            )
            self._audit(conn, "update", "budget", budget_id, payload)
            return self.get_budget(budget_id, conn=conn)

    def delete_budget(self, budget_id: int) -> dict[str, Any]:
        self.get_budget(budget_id)
        with connect(self.db_path) as conn:
            conn.execute("DELETE FROM budgets WHERE id = ?", (budget_id,))
            self._audit(conn, "delete", "budget", budget_id, {})
        return {"status": "deleted", "id": budget_id}

    def summary(self, filters: dict[str, Any] | None = None) -> dict[str, Any]:
        transactions = self.list_transactions(filters)
        income = sum(t["amount"] for t in transactions if t["type"] == "income")
        expense = sum(t["amount"] for t in transactions if t["type"] == "expense")
        return {
            "income": round(income, 2),
            "expense": round(expense, 2),
            "net": round(income - expense, 2),
            "transaction_count": len(transactions),
            "accounts": self.list_accounts(),
        }

    def cashflow(self, month: str) -> dict[str, Any]:
        month = validate_month(month)
        with connect(self.db_path) as conn:
            rows = rows_to_dicts(
                conn.execute(
                    """
                    SELECT occurred_on,
                           SUM(CASE WHEN type = 'income' THEN amount ELSE 0 END) AS income,
                           SUM(CASE WHEN type = 'expense' THEN amount ELSE 0 END) AS expense
                    FROM transactions
                    WHERE substr(occurred_on, 1, 7) = ?
                    GROUP BY occurred_on
                    ORDER BY occurred_on
                    """,
                    (month,),
                )
            )
        for row in rows:
            row["net"] = round((row["income"] or 0) - (row["expense"] or 0), 2)
        return {
            "month": month,
            "days": rows,
            "income": round(sum(row["income"] or 0 for row in rows), 2),
            "expense": round(sum(row["expense"] or 0 for row in rows), 2),
            "net": round(sum(row["net"] for row in rows), 2),
        }

    def budget_report(self, month: str) -> dict[str, Any]:
        month = validate_month(month)
        with connect(self.db_path) as conn:
            rows = rows_to_dicts(
                conn.execute(
                    """
                    SELECT b.id,
                           b.month,
                           b.limit_amount,
                           c.id AS category_id,
                           c.name AS category_name,
                           COALESCE(SUM(t.amount), 0) AS spent
                    FROM budgets b
                    JOIN categories c ON c.id = b.category_id
                    LEFT JOIN transactions t
                      ON t.category_id = c.id
                     AND t.type = 'expense'
                     AND substr(t.occurred_on, 1, 7) = b.month
                    WHERE b.month = ?
                    GROUP BY b.id
                    ORDER BY c.name
                    """,
                    (month,),
                )
            )
        for row in rows:
            row["remaining"] = round(row["limit_amount"] - row["spent"], 2)
            row["usage_percent"] = 0 if row["limit_amount"] == 0 else round((row["spent"] / row["limit_amount"]) * 100, 2)
        return {"month": month, "budgets": rows}

    def seed(self) -> dict[str, Any]:
        with connect(self.db_path) as conn:
            has_accounts = conn.execute("SELECT COUNT(*) AS total FROM accounts").fetchone()["total"]
        if has_accounts:
            return {"status": "skipped", "message": "Banco ja possui dados"}

        conta = self.create_account({"name": "Conta Corrente", "type": "checking", "opening_balance": 1500})
        carteira = self.create_account({"name": "Carteira", "type": "cash", "opening_balance": 250})
        salario = self.create_category({"name": "Salario", "type": "income"})
        alimentacao = self.create_category({"name": "Alimentacao", "type": "expense"})
        moradia = self.create_category({"name": "Moradia", "type": "expense"})
        transporte = self.create_category({"name": "Transporte", "type": "expense"})
        self.create_transaction(
            {
                "account_id": conta["id"],
                "category_id": salario["id"],
                "type": "income",
                "amount": 5000,
                "description": "Salario mensal",
                "occurred_on": f"{today_iso()[:8]}01",
            }
        )
        self.create_transaction(
            {
                "account_id": conta["id"],
                "category_id": moradia["id"],
                "type": "expense",
                "amount": 1800,
                "description": "Aluguel",
                "occurred_on": f"{today_iso()[:8]}05",
            }
        )
        self.create_transaction(
            {
                "account_id": carteira["id"],
                "category_id": alimentacao["id"],
                "type": "expense",
                "amount": 82.9,
                "description": "Mercado",
                "occurred_on": today_iso(),
            }
        )
        self.create_transaction(
            {
                "account_id": conta["id"],
                "category_id": transporte["id"],
                "type": "expense",
                "amount": 220,
                "description": "Transporte",
                "occurred_on": today_iso(),
            }
        )
        month = today_iso()[:7]
        self.create_budget({"category_id": alimentacao["id"], "month": month, "limit_amount": 900})
        self.create_budget({"category_id": moradia["id"], "month": month, "limit_amount": 2000})
        self.create_budget({"category_id": transporte["id"], "month": month, "limit_amount": 400})
        return {"status": "ok", "message": "Dados de exemplo criados"}
