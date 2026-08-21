from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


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


@dataclass(slots=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]
    success: bool
    result: Any = None
    error: str | None = None


@dataclass(slots=True)
class WorkflowState:
    ticket_id: str
    message: str
    order_id: str | None = None
    category: TicketCategory | None = None
    status: WorkflowStatus = WorkflowStatus.NEW
    current_step: str = "created"
    order: dict[str, Any] | None = None
    logistics: dict[str, Any] | None = None
    policy: dict[str, Any] | None = None
    proposed_action: str | None = None
    proposed_amount_cents: int = 0
    requires_approval: bool = False
    approval_decision: bool | None = None
    completed_steps: list[str] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    final_response: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["category"] = self.category.value if self.category else None
        data["status"] = self.status.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WorkflowState":
        restored = dict(data)
        restored["category"] = (
            TicketCategory(restored["category"]) if restored.get("category") else None
        )
        restored["status"] = WorkflowStatus(restored["status"])
        restored["tool_calls"] = [ToolCall(**item) for item in restored.get("tool_calls", [])]
        return cls(**restored)

