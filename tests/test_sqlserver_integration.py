from __future__ import annotations

import os
import uuid

import pytest

from support_agent.database import BusinessStore
from support_agent.model_client import RuleBasedModelClient
from support_agent.models import WorkflowStatus
from support_agent.workflow import SupportWorkflow


@pytest.mark.sqlserver
@pytest.mark.skipif(not os.getenv("TEST_SQLSERVER_URL"), reason="TEST_SQLSERVER_URL is not set")
def test_sqlserver_checkpoint_and_unique_refund() -> None:
    store = BusinessStore(os.environ["TEST_SQLSERVER_URL"])
    store.initialize()
    store.seed_demo_data()
    ticket_id = f"SQL-{uuid.uuid4().hex[:12]}"
    workflow = SupportWorkflow(store, RuleBasedModelClient())

    state = workflow.start(ticket_id=ticket_id, order_id="A100", message="订单延迟五天")

    assert state.status is WorkflowStatus.COMPLETED
    assert store.count_refunds(f"{ticket_id}:refund") == 1
    assert store.load_checkpoint(ticket_id).status is WorkflowStatus.COMPLETED
