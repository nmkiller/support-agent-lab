from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, Integer, String, UnicodeText, UniqueConstraint, create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .models import WorkflowState


class DuplicateTicketError(RuntimeError):
    pass


class SimulatedTimeout(RuntimeError):
    """The financial action committed, but the response was lost."""


class Base(DeclarativeBase):
    pass


class OrderRecord(Base):
    __tablename__ = "orders"

    order_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_name: Mapped[str] = mapped_column(String(128))
    amount_cents: Mapped[int] = mapped_column(Integer)
    order_status: Mapped[str] = mapped_column(String(32))
    logistics_status: Mapped[str] = mapped_column(String(32))
    delay_days: Mapped[int] = mapped_column(Integer, default=0)


class RefundRecord(Base):
    __tablename__ = "refunds"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_refund_idempotency_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str] = mapped_column(String(64), index=True)
    order_id: Mapped[str] = mapped_column(String(64))
    amount_cents: Mapped[int] = mapped_column(Integer)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), default="succeeded")


class WorkflowCheckpoint(Base):
    __tablename__ = "workflow_checkpoints"

    ticket_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    state_json: Mapped[str] = mapped_column(UnicodeText)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC)
    )


class BusinessStore:
    """SQLAlchemy repository; use a mssql+pyodbc URL in production."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        self.engine = create_engine(database_url, pool_pre_ping=True, connect_args=connect_args)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self._refund_timeouts: set[str] = set()

    @classmethod
    def from_sqlite_path(cls, path: str | Path) -> "BusinessStore":
        normalized = Path(path).resolve().as_posix()
        return cls(f"sqlite+pysqlite:///{normalized}")

    def initialize(self) -> None:
        Base.metadata.create_all(self.engine)

    def seed_demo_data(self) -> None:
        rows = [
            OrderRecord(order_id="A100", customer_name="Lin", amount_cents=8900, order_status="paid", logistics_status="delivered_late", delay_days=5),
            OrderRecord(order_id="A200", customer_name="Chen", amount_cents=12999, order_status="paid", logistics_status="delivered", delay_days=0),
            OrderRecord(order_id="A300", customer_name="Wang", amount_cents=3999, order_status="paid", logistics_status="in_transit", delay_days=1),
        ]
        with self.sessions() as session:
            for row in rows:
                if session.get(OrderRecord, row.order_id) is None:
                    session.add(row)
            session.commit()

    def get_order(self, order_id: str) -> dict[str, Any]:
        with self.sessions() as session:
            row = session.get(OrderRecord, order_id)
            if row is None:
                raise LookupError(f"order {order_id!r} was not found")
            return {
                "order_id": row.order_id,
                "customer_name": row.customer_name,
                "amount_cents": row.amount_cents,
                "order_status": row.order_status,
                "logistics_status": row.logistics_status,
                "delay_days": row.delay_days,
            }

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
                "allowed_actions": ["refund", "reply_only"],
                "max_compensation_cents": 2000,
                "auto_approval_limit_cents": 5000,
            },
            "damaged": {
                "policy_id": "DAMAGE-01",
                "rule": "A verified damaged item may receive a refund up to the paid amount.",
                "allowed_actions": ["refund", "reply_only"],
                "refund_up_to_order_amount": True,
                "auto_approval_limit_cents": 5000,
            },
            "general": {
                "policy_id": "GENERAL-01",
                "rule": "Collect more information before taking a financial action.",
                "allowed_actions": ["reply_only"],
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
        with self.sessions() as session:
            existing = session.scalar(
                select(RefundRecord).where(RefundRecord.idempotency_key == idempotency_key)
            )
            if existing is not None:
                return self._refund_dict(existing, reused=True)
            record = RefundRecord(
                ticket_id=ticket_id,
                order_id=order_id,
                amount_cents=amount_cents,
                idempotency_key=idempotency_key,
            )
            session.add(record)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                existing = session.scalar(
                    select(RefundRecord).where(RefundRecord.idempotency_key == idempotency_key)
                )
                if existing is None:
                    raise
                return self._refund_dict(existing, reused=True)

        if idempotency_key in self._refund_timeouts:
            self._refund_timeouts.remove(idempotency_key)
            raise SimulatedTimeout("refund succeeded but the response timed out")
        return self._refund_dict(record, reused=False)

    @staticmethod
    def _refund_dict(record: RefundRecord, *, reused: bool) -> dict[str, Any]:
        return {
            "id": record.id,
            "ticket_id": record.ticket_id,
            "order_id": record.order_id,
            "amount_cents": record.amount_cents,
            "idempotency_key": record.idempotency_key,
            "status": record.status,
            "reused": reused,
        }

    def count_refunds(self, idempotency_key: str) -> int:
        with self.sessions() as session:
            return int(
                session.scalar(
                    select(func.count()).select_from(RefundRecord).where(
                        RefundRecord.idempotency_key == idempotency_key
                    )
                )
                or 0
            )

    def create_checkpoint(self, state: WorkflowState) -> None:
        with self.sessions() as session:
            session.add(
                WorkflowCheckpoint(
                    ticket_id=state.ticket_id,
                    state_json=json.dumps(state.to_dict(), ensure_ascii=False),
                )
            )
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                raise DuplicateTicketError(f"ticket {state.ticket_id!r} already exists") from exc

    def save_checkpoint(self, state: WorkflowState) -> None:
        payload = json.dumps(state.to_dict(), ensure_ascii=False)
        with self.sessions() as session:
            row = session.get(WorkflowCheckpoint, state.ticket_id)
            if row is None:
                session.add(WorkflowCheckpoint(ticket_id=state.ticket_id, state_json=payload))
            else:
                row.state_json = payload
                row.updated_at = datetime.now(UTC)
            session.commit()

    def load_checkpoint(self, ticket_id: str) -> WorkflowState:
        with self.sessions() as session:
            row = session.get(WorkflowCheckpoint, ticket_id)
            if row is None:
                raise LookupError(f"checkpoint for ticket {ticket_id!r} was not found")
            return WorkflowState.from_dict(json.loads(row.state_json))

    def dispose(self) -> None:
        self.engine.dispose()

