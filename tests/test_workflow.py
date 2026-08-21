from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from support_agent.models import WorkflowStatus
from support_agent.database import BusinessStore
from support_agent.model_client import RuleBasedModelClient, SolutionDecision
from support_agent.workflow import SupportWorkflow


class SupportWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        database = Path(self.temp_dir.name) / "test.db"
        self.store = BusinessStore.from_sqlite_path(database)
        self.store.initialize()
        self.store.seed_demo_data()
        self.workflow = SupportWorkflow(self.store, RuleBasedModelClient())

    def tearDown(self) -> None:
        self.store.dispose()
        self.temp_dir.cleanup()

    def test_delayed_order_is_compensated_automatically(self) -> None:
        state = self.workflow.start(
            ticket_id="T-001",
            order_id="A100",
            message="订单晚到了五天，请处理",
        )

        self.assertEqual(state.status, WorkflowStatus.COMPLETED)
        self.assertEqual(state.proposed_amount_cents, 2000)
        self.assertEqual(self.store.count_refunds("T-001:refund"), 1)

    def test_high_value_refund_waits_for_human_approval(self) -> None:
        state = self.workflow.start(
            ticket_id="T-002",
            order_id="A200",
            message="商品破损，我想退款",
        )
        self.assertEqual(state.status, WorkflowStatus.WAITING_APPROVAL)
        self.assertEqual(self.store.count_refunds("T-002:refund"), 0)

        resumed = self.workflow.resume("T-002", approved=True)
        self.assertEqual(resumed.status, WorkflowStatus.COMPLETED)
        self.assertEqual(self.store.count_refunds("T-002:refund"), 1)

    def test_idempotency_prevents_duplicate_refund_after_timeout(self) -> None:
        self.store.inject_refund_timeout_once("T-003:refund")
        state = self.workflow.start(
            ticket_id="T-003",
            order_id="A100",
            message="物流延迟五天",
        )

        refund_calls = [call for call in state.tool_calls if call.name == "create_refund"]
        self.assertEqual(state.status, WorkflowStatus.COMPLETED)
        self.assertEqual(len(refund_calls), 2)
        self.assertFalse(refund_calls[0].success)
        self.assertTrue(refund_calls[1].result["reused"])
        self.assertEqual(self.store.count_refunds("T-003:refund"), 1)

    def test_checkpoint_can_resume_after_an_interruption(self) -> None:
        paused = self.workflow.start(
            ticket_id="T-004",
            order_id="A100",
            message="订单延迟了",
            stop_after="policy",
        )
        self.assertEqual(paused.status, WorkflowStatus.PAUSED)

        new_store = BusinessStore(self.store.database_url)
        new_process = SupportWorkflow(new_store, RuleBasedModelClient())
        resumed = new_process.resume("T-004")
        self.assertEqual(resumed.status, WorkflowStatus.COMPLETED)
        self.assertEqual(resumed.completed_steps.count("policy"), 1)
        new_store.dispose()

    def test_reviewer_rejects_model_amount_above_order_total(self) -> None:
        class UnsafeModel(RuleBasedModelClient):
            def propose_solution(self, context):
                return SolutionDecision(
                    action="refund",
                    amount_cents=999999,
                    rationale="Unsafe proposal for guardrail testing.",
                    customer_message="refund",
                )

        workflow = SupportWorkflow(self.store, UnsafeModel())
        state = workflow.start(
            ticket_id="T-005",
            order_id="A100",
            message="订单延迟五天",
        )
        self.assertEqual(state.status, WorkflowStatus.FAILED)
        self.assertIn("exceeds the paid order amount", state.errors[-1])


if __name__ == "__main__":
    unittest.main()
