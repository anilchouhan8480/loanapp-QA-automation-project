"""Read-only database access for checks the API can't show (stored values, audit rows, integrity)."""

from __future__ import annotations

import allure
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


def _read_only_engine(url: str) -> Engine:
    if url.startswith("sqlite:///"):
        path = url.removeprefix("sqlite:///")
        return create_engine(f"sqlite:///file:{path}?mode=ro&uri=true", connect_args={"timeout": 30})
    # PostgreSQL: every transaction is read-only, so a test can never change data behind the app's back.
    return create_engine(url, connect_args={"options": "-c default_transaction_read_only=on"})


class Database:
    def __init__(self, url: str) -> None:
        self.url = url
        self.engine = _read_only_engine(url)

    def rows(self, sql: str, **params) -> list[dict]:
        with allure.step(f"SQL: {' '.join(sql.split())[:100]}"), self.engine.connect() as connection:
            result = [dict(row._mapping) for row in connection.execute(text(sql), params)]
            allure.attach(
                f"{sql.strip()}\nparams: {params}\n\n{len(result)} row(s)\n"
                + "\n".join(str(row) for row in result[:50]),
                name="SQL result",
                attachment_type=allure.attachment_type.TEXT,
            )
            return result

    def row(self, sql: str, **params) -> dict:
        result = self.rows(sql, **params)
        if len(result) != 1:
            raise AssertionError(f"Expected exactly one row, got {len(result)}")
        return result[0]

    def scalar(self, sql: str, **params):
        return next(iter(self.row(sql, **params).values()))

    # Shortcuts for the tables tests look at most.
    def loan(self, loan_id: int) -> dict:
        return self.row("SELECT * FROM loans WHERE id = :id", id=loan_id)

    def installments(self, loan_id: int) -> list[dict]:
        return self.rows("SELECT * FROM installments WHERE loan_id = :id ORDER BY number", id=loan_id)

    def audit_events(self, loan_id: int) -> list[dict]:
        return self.rows("SELECT * FROM audit_events WHERE loan_id = :id ORDER BY id", id=loan_id)

    def dispose(self) -> None:
        self.engine.dispose()
