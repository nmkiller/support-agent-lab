from __future__ import annotations

from enum import StrEnum
from typing import Literal
from typing import Any

from pydantic import BaseModel, Field


class TicketCategory(StrEnum):
    DELAYED = "delayed"
    DAMAGED = "damaged"
    GENERAL = "general"


class WorkflowStatus(StrEnum):
    NEW = "new"
    RUNNING = "running"
    PAUSED = "paused"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"


class ToolCall(BaseModel):
    name: str
    arguments: dict[str, Any]
    success: bool
    result: Any = None
    error: str | None = None


class TriageDecision(BaseModel):
    category: TicketCategory
    order_id: str | None = None
    rationale: str = Field(min_length=1, max_length=500)


class SolutionDecision(BaseModel):
    action: Literal["refund", "reply_only"]
    amount_cents: int = Field(ge=0)
    rationale: str = Field(min_length=1, max_length=1000)
    customer_message: str = Field(min_length=1, max_length=1000)


class WorkflowState(BaseModel):
    ticket_id: str
    message: str
    order_id: str | None = None
    category: TicketCategory | None = None
    status: WorkflowStatus = WorkflowStatus.NEW
    current_step: str = "created"
    order: dict[str, Any] | None = None
    logistics: dict[str, Any] | None = None
    policy: dict[str, Any] | None = None
    proposed_action: Literal["refund", "reply_only"] | None = None
    proposed_amount_cents: int = 0
    requires_approval: bool = False
    approval_decision: bool | None = None
    triage_rationale: str = ""
    solution_rationale: str = ""
    draft_customer_message: str = ""
    completed_steps: list[str] = Field(default_factory=list)
    tool_calls: list[ToolCall] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    final_response: str = ""

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WorkflowState":
        return cls.model_validate(data)


class TicketCreate(BaseModel):
    ticket_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=2, max_length=4000)
    order_id: str | None = Field(default=None, max_length=64)


class ApprovalRequest(BaseModel):
    approved: bool
