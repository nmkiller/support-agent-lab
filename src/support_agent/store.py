from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .models import WorkflowState


class SimulatedTimeout(RuntimeError):
    """The remote action succeeded, but its response was lost."""


class BusinessStore:
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = str(database_path)
        self._refund_timeouts: set[str] = set()
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    customer_name TEXT NOT NULL,
                    amount_cents INTEGER NOT NULL,
                    order_status TEXT NOT NULL,
                    logistics_status TEXT NOT NULL,
                    delay_days INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS refunds (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket_id TEXT NOT NULL,
                    order_id TEXT NOT NULL,
                    amount_cents INTEGER NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL DEFAULT 'succeeded'
                );

                CREATE TABLE IF NOT EXISTS workflow_checkpoints (
                    ticket_id TEXT PRIMARY KEY,
                    state_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                """
            )

    def seed_demo_data(self) -> None:
        rows = [
            ("A100", "Lin", 8900, "paid", "delivered_late", 5),
            ("A200", "Chen", 12999, "paid", "delivered", 0),
            ("A300", "Wang", 3999, "paid", "in_transit", 1),
        ]
        with self._connect() as connection:
            connection.executemany(
                """
                INSERT OR IGNORE INTO orders
                (order_id, customer_name, amount_cents, order_status, logistics_status, delay_days)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def get_order(self, order_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM orders WHERE order_id = ?", (order_id,)
            ).fetchone()
        if row is None:
            raise LookupError(f"order {order_id!r} was not found")
        return dict(row)

    def get_logistics(self, order_id: str) -> dict[str, Any]:
        order = self.get_order(order_id)
        return {
            "order_id": order_id,
            "status": order["logistics_status"],
            "delay_days": order["delay_days"],
        }

    def search_policy(self, category: str) -> dict[str, Any]:
        policies = {
            "delayed": {
                "policy_id": "DELIVERY-01",
                "rule": "Delivery delays of at least 3 days may receive up to CNY 20 compensation.",
                "max_compensation_cents": 2000,
                "auto_approval_limit_cents": 5000,
            },
            "damaged": {
                "policy_id": "DAMAGE-01",
                "rule": "A verified damaged item may receive a refund up to the paid amount.",
                "refund_up_to_order_amount": True,
                "auto_approval_limit_cents": 5000,
            },
            "general": {
                "policy_id": "GENERAL-01",
                "rule": "Collect more information before taking a financial action.",
                "auto_approval_limit_cents": 0,
            },
        }
        return policies[category]

    def inject_refund_timeout_once(self, idempotency_key: str) -> None:
        self._refund_timeouts.add(idempotency_key)

    def create_refund(
        self,
        *,
        ticket_id: str,
        order_id: str,
        amount_cents: int,
        idempotency_key: str,
    ) -> dict[str, Any]:
        with self._connect() as connection:
            existing = connection.execute(
                "SELECT * FROM refunds WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            if existing is not None:
                result = dict(existing)
                result["reused"] = True
                return result

            cursor = connection.execute(
                """
                INSERT INTO refunds (ticket_id, order_id, amount_cents, idempotency_key)
                VALUES (?, ?, ?, ?)
                """,
                (ticket_id, order_id, amount_cents, idempotency_key),
            )
            refund_id = cursor.lastrowid

        if idempotency_key in self._refund_timeouts:
            self._refund_timeouts.remove(idempotency_key)
            raise SimulatedTimeout("refund succeeded but the response timed out")

        return {
            "id": refund_id,
            "ticket_id": ticket_id,
            "order_id": order_id,
            "amount_cents": amount_cents,
            "idempotency_key": idempotency_key,
            "status": "succeeded",
            "reused": False,
        }

    def count_refunds(self, idempotency_key: str) -> int:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS count FROM refunds WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
        return int(row["count"])

    def save_checkpoint(self, state: WorkflowState) -> None:
        payload = json.dumps(state.to_dict(), ensure_ascii=False)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO workflow_checkpoints (ticket_id, state_json)
                VALUES (?, ?)
                ON CONFLICT(ticket_id) DO UPDATE SET
                    state_json = excluded.state_json,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (state.ticket_id, payload),
            )

    def load_checkpoint(self, ticket_id: str) -> WorkflowState:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT state_json FROM workflow_checkpoints WHERE ticket_id = ?",
                (ticket_id,),
            ).fetchone()
        if row is None:
            raise LookupError(f"checkpoint for ticket {ticket_id!r} was not found")
        return WorkflowState.from_dict(json.loads(row["state_json"]))
