from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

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

    def run(self, state: WorkflowState) -> None:
        message = state.message.lower()
        if any(token in message for token in ("破损", "损坏", "damaged", "broken")):
            state.category = TicketCategory.DAMAGED
        elif any(token in message for token in ("延迟", "晚到", "delay", "late")):
            state.category = TicketCategory.DELAYED
        else:
            state.category = TicketCategory.GENERAL

        if not state.order_id:
            match = re.search(r"\b[A-Za-z]\d{3,}\b", state.message)
            if match:
                state.order_id = match.group(0).upper()
        if not state.order_id:
            raise ValueError("an order ID is required")


class OrderAgent:
    name = "order_investigation"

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

    def run(self, state: WorkflowState) -> None:
        assert state.order is not None and state.policy is not None
        if state.category is TicketCategory.DELAYED:
            delay_days = int((state.logistics or {}).get("delay_days", 0))
            state.proposed_action = "refund" if delay_days >= 3 else "reply_only"
            state.proposed_amount_cents = (
                int(state.policy["max_compensation_cents"]) if delay_days >= 3 else 0
            )
        elif state.category is TicketCategory.DAMAGED:
            state.proposed_action = "refund"
            state.proposed_amount_cents = int(state.order["amount_cents"])
        else:
            state.proposed_action = "reply_only"
            state.proposed_amount_cents = 0

        limit = int(state.policy.get("auto_approval_limit_cents", 0))
        state.requires_approval = state.proposed_amount_cents > limit


class ReviewerAgent:
    name = "review"

    def run(self, state: WorkflowState) -> None:
        assert state.order is not None and state.policy is not None
        amount = state.proposed_amount_cents
        if amount < 0:
            raise ValueError("a financial action cannot have a negative amount")
        if amount > int(state.order["amount_cents"]):
            raise ValueError("proposed refund exceeds the paid order amount")
        if state.category is TicketCategory.DELAYED:
            maximum = int(state.policy["max_compensation_cents"])
            if amount > maximum:
                raise ValueError("delay compensation exceeds the policy limit")
        if state.proposed_action == "refund" and amount == 0:
            raise ValueError("refund action requires a positive amount")

