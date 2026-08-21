from __future__ import annotations

from collections.abc import Callable

from .agents import (
    OrderAgent,
    PolicyAgent,
    ReviewerAgent,
    SolutionAgent,
    ToolRunner,
    TriageAgent,
)
from .database import BusinessStore
from .model_client import ModelClient
from .models import WorkflowState, WorkflowStatus


class SupportWorkflow:
    """A deterministic baseline orchestrator that can later be mapped to LangGraph."""

    def __init__(
        self,
        store: BusinessStore,
        model: ModelClient,
        max_tool_retries: int = 3,
    ) -> None:
        self.store = store
        self.max_tool_retries = max_tool_retries
        tools = ToolRunner()
        self.steps: list[tuple[str, Callable[[WorkflowState], None]]] = [
            ("triage", TriageAgent(model).run),
            ("order", OrderAgent(store, tools).run),
            ("policy", PolicyAgent(store, tools).run),
            ("solution", SolutionAgent(model).run),
            ("reviewer", ReviewerAgent().run),
        ]
        self.tools = tools

    def start(
        self,
        *,
        ticket_id: str,
        message: str,
        order_id: str | None = None,
        stop_after: str | None = None,
    ) -> WorkflowState:
        state = WorkflowState(ticket_id=ticket_id, message=message, order_id=order_id)
        self.store.create_checkpoint(state)
        return self._continue(state, stop_after=stop_after)

    def resume(
        self,
        ticket_id: str,
        *,
        approved: bool | None = None,
        stop_after: str | None = None,
    ) -> WorkflowState:
        state = self.store.load_checkpoint(ticket_id)
        if state.status is WorkflowStatus.WAITING_APPROVAL:
            if approved is None:
                return state
            state.approval_decision = approved
            if not approved:
                state.status = WorkflowStatus.COMPLETED
                state.current_step = "approval_rejected"
                state.final_response = "人工审核拒绝了该退款方案，未执行资金操作。"
                self.store.save_checkpoint(state)
                return state
        return self._continue(state, stop_after=stop_after)

    def _continue(
        self, state: WorkflowState, *, stop_after: str | None = None
    ) -> WorkflowState:
        state.status = WorkflowStatus.RUNNING
        try:
            for step_name, step in self.steps:
                if step_name in state.completed_steps:
                    continue
                state.current_step = step_name
                step(state)
                state.completed_steps.append(step_name)
                self.store.save_checkpoint(state)
                if stop_after == step_name:
                    state.status = WorkflowStatus.PAUSED
                    self.store.save_checkpoint(state)
                    return state

            if state.requires_approval and state.approval_decision is not True:
                state.status = WorkflowStatus.WAITING_APPROVAL
                state.current_step = "human_approval"
                self.store.save_checkpoint(state)
                return state

            self._execute_action(state)
            state.status = WorkflowStatus.COMPLETED
            state.current_step = "completed"
            amount = state.proposed_amount_cents / 100
            if state.proposed_action == "refund":
                state.final_response = f"工单处理完成，已退款/补偿 CNY {amount:.2f}。"
            else:
                state.final_response = "工单处理完成，本次无需资金操作。"
            self.store.save_checkpoint(state)
            return state
        except Exception as exc:
            state.errors.append(str(exc))
            state.status = WorkflowStatus.FAILED
            self.store.save_checkpoint(state)
            return state

    def _execute_action(self, state: WorkflowState) -> None:
        if "execute_action" in state.completed_steps:
            return
        if state.proposed_action != "refund":
            state.completed_steps.append("execute_action")
            return
        assert state.order_id is not None
        idempotency_key = f"{state.ticket_id}:refund"
        last_error: Exception | None = None
        for _ in range(self.max_tool_retries):
            try:
                self.tools.call(
                    state,
                    "create_refund",
                    self.store.create_refund,
                    ticket_id=state.ticket_id,
                    order_id=state.order_id,
                    amount_cents=state.proposed_amount_cents,
                    idempotency_key=idempotency_key,
                )
                state.completed_steps.append("execute_action")
                return
            except Exception as exc:
                last_error = exc
                state.errors.append(f"create_refund retry: {exc}")
                self.store.save_checkpoint(state)
        assert last_error is not None
        raise last_error
