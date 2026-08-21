from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .model_client import ModelClient
from .models import TicketCategory, ToolCall, WorkflowState
from .store import BusinessStore


class ToolRunner:
    """Records every tool call so retries and failures remain auditable."""

    def call(
        self,
        state: WorkflowState,
        name: str,
        function: Callable[..., Any],
        **arguments: Any,
    ) -> Any:
        try:
            result = function(**arguments)
        except Exception as exc:
            state.tool_calls.append(
                ToolCall(name=name, arguments=arguments, success=False, error=str(exc))
            )
            raise
        state.tool_calls.append(
            ToolCall(name=name, arguments=arguments, success=True, result=result)
        )
        return result


class TriageAgent:
    name = "triage"

    def __init__(self, model: ModelClient) -> None:
        self.model = model

    def run(self, state: WorkflowState) -> None:
        decision = self.model.classify_ticket(state.message, state.order_id)
        state.category = decision.category
        state.order_id = state.order_id or decision.order_id
        state.triage_rationale = decision.rationale
        if not state.order_id:
            raise ValueError("an order ID is required")


class OrderAgent:
    name = "order"

    def __init__(self, store: BusinessStore, tools: ToolRunner) -> None:
        self.store = store
        self.tools = tools

    def run(self, state: WorkflowState) -> None:
        assert state.order_id is not None
        state.order = self.tools.call(
            state, "get_order", self.store.get_order, order_id=state.order_id
        )
        state.logistics = self.tools.call(
            state, "get_logistics", self.store.get_logistics, order_id=state.order_id
        )


class PolicyAgent:
    name = "policy"

    def __init__(self, store: BusinessStore, tools: ToolRunner) -> None:
        self.store = store
        self.tools = tools

    def run(self, state: WorkflowState) -> None:
        assert state.category is not None
        state.policy = self.tools.call(
            state,
            "search_policy",
            self.store.search_policy,
            category=state.category.value,
        )


class SolutionAgent:
    name = "solution"

    def __init__(self, model: ModelClient) -> None:
        self.model = model

    def run(self, state: WorkflowState) -> None:
        assert state.category and state.order and state.logistics and state.policy
        decision = self.model.propose_solution(
            {
                "category": state.category.value,
                "order": state.order,
                "logistics": state.logistics,
                "policy": state.policy,
            }
        )
        state.proposed_action = decision.action
        state.proposed_amount_cents = decision.amount_cents
        state.solution_rationale = decision.rationale
        state.draft_customer_message = decision.customer_message


class ReviewerAgent:
    name = "reviewer"

    def run(self, state: WorkflowState) -> None:
        assert state.order is not None and state.policy is not None
        action = state.proposed_action
        amount = state.proposed_amount_cents
        if action not in set(state.policy["allowed_actions"]):
            raise ValueError(f"action {action!r} is not allowed by policy")
        if amount < 0:
            raise ValueError("a financial action cannot have a negative amount")
        if amount > int(state.order["amount_cents"]):
            raise ValueError("proposed refund exceeds the paid order amount")
        if state.category is TicketCategory.DELAYED:
            maximum = int(state.policy["max_compensation_cents"])
            if amount > maximum:
                raise ValueError("delay compensation exceeds the policy limit")
        if action == "refund" and amount == 0:
            raise ValueError("refund action requires a positive amount")
        if action == "reply_only" and amount != 0:
            raise ValueError("reply_only cannot carry a financial amount")
        limit = int(state.policy.get("auto_approval_limit_cents", 0))
        state.requires_approval = action == "refund" and amount > limit
