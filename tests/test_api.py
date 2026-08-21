from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from support_agent.api import create_app
from support_agent.config import Settings
from support_agent.database import BusinessStore
from support_agent.model_client import RuleBasedModelClient


def make_client(tmp_path: Path, model=None) -> TestClient:
    store = BusinessStore.from_sqlite_path(tmp_path / "api.db")
    settings = Settings(model_backend="fake", database_url=store.database_url)
    app = create_app(
        settings=settings,
        store=store,
        model_client=model or RuleBasedModelClient(),
    )
    return TestClient(app)


def test_create_and_query_ticket(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        created = client.post(
            "/tickets",
            json={"ticket_id": "API-001", "order_id": "A100", "message": "订单晚到五天"},
        )
        assert created.status_code == 201
        assert created.json()["status"] == "completed"

        queried = client.get("/tickets/API-001")
        assert queried.status_code == 200
        assert queried.json()["ticket_id"] == "API-001"


def test_approval_endpoint_resumes_high_value_refund(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        created = client.post(
            "/tickets",
            json={"ticket_id": "API-002", "order_id": "A200", "message": "商品破损要退款"},
        )
        assert created.json()["status"] == "waiting_approval"

        approved = client.post("/tickets/API-002/approval", json={"approved": True})
        assert approved.status_code == 200
        assert approved.json()["status"] == "completed"
        assert approved.json()["approval_decision"] is True


def test_duplicate_ticket_returns_conflict(tmp_path: Path) -> None:
    payload = {"ticket_id": "API-003", "order_id": "A100", "message": "订单延迟"}
    with make_client(tmp_path) as client:
        assert client.post("/tickets", json=payload).status_code == 201
        assert client.post("/tickets", json=payload).status_code == 409


def test_failed_model_step_can_resume_without_repeating_completed_steps(tmp_path: Path) -> None:
    class FailOnceModel(RuleBasedModelClient):
        def __init__(self) -> None:
            self.calls = 0

        def propose_solution(self, context):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("transient model outage")
            return super().propose_solution(context)

    with make_client(tmp_path, FailOnceModel()) as client:
        created = client.post(
            "/tickets",
            json={"ticket_id": "API-004", "order_id": "A100", "message": "订单晚到五天"},
        )
        assert created.json()["status"] == "failed"
        assert created.json()["completed_steps"] == ["triage", "order", "policy"]

        resumed = client.post("/tickets/API-004/resume")
        assert resumed.status_code == 200
        assert resumed.json()["status"] == "completed"
        assert resumed.json()["completed_steps"].count("order") == 1
