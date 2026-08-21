from __future__ import annotations

import json
import re
import time
from typing import Any, Protocol, TypeVar

from openai import OpenAI
from pydantic import BaseModel

from .models import SolutionDecision, TicketCategory, TriageDecision


class ModelCallError(RuntimeError):
    pass


class ModelClient(Protocol):
    def classify_ticket(self, message: str, order_id: str | None) -> TriageDecision: ...

    def propose_solution(self, context: dict[str, Any]) -> SolutionDecision: ...


class RuleBasedModelClient:
    """Deterministic test double; production uses OpenAIModelClient."""

    def classify_ticket(self, message: str, order_id: str | None) -> TriageDecision:
        lowered = message.lower()
        if any(token in lowered for token in ("破损", "损坏", "damaged", "broken")):
            category = TicketCategory.DAMAGED
        elif any(token in lowered for token in ("延迟", "晚到", "delay", "late")):
            category = TicketCategory.DELAYED
        else:
            category = TicketCategory.GENERAL
        if not order_id:
            match = re.search(r"\b[A-Za-z]\d{3,}\b", message)
            order_id = match.group(0).upper() if match else None
        return TriageDecision(
            category=category,
            order_id=order_id,
            rationale="Rule-based classification used for tests.",
        )

    def propose_solution(self, context: dict[str, Any]) -> SolutionDecision:
        category = TicketCategory(context["category"])
        order = context["order"]
        logistics = context["logistics"]
        policy = context["policy"]
        if category is TicketCategory.DELAYED and int(logistics["delay_days"]) >= 3:
            return SolutionDecision(
                action="refund",
                amount_cents=int(policy["max_compensation_cents"]),
                rationale="The delay meets the compensation threshold.",
                customer_message="订单延迟已核实，建议按政策发放补偿。",
            )
        if category is TicketCategory.DAMAGED:
            return SolutionDecision(
                action="refund",
                amount_cents=int(order["amount_cents"]),
                rationale="The damaged-item policy permits a refund up to the paid amount.",
                customer_message="商品破损已记录，建议退还订单实付金额。",
            )
        return SolutionDecision(
            action="reply_only",
            amount_cents=0,
            rationale="The available facts do not authorize a financial action.",
            customer_message="当前信息不足以执行退款，请补充问题详情。",
        )


OutputModel = TypeVar("OutputModel", bound=BaseModel)


class OpenAIModelClient:
    """OpenAI Responses API adapter with strict JSON Schema output."""

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str,
        max_retries: int = 3,
        retry_delay_seconds: float = 0.25,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.max_retries = max_retries
        self.retry_delay_seconds = retry_delay_seconds
        self._client: OpenAI | None = None

    @property
    def client(self) -> OpenAI:
        if not self.api_key:
            raise ModelCallError("OPENAI_API_KEY is not configured")
        if self._client is None:
            self._client = OpenAI(api_key=self.api_key)
        return self._client

    def classify_ticket(self, message: str, order_id: str | None) -> TriageDecision:
        return self._structured_response(
            TriageDecision,
            instructions=(
                "You are the Triage node of a customer-support workflow. "
                "Classify only as delayed, damaged, or general. Extract an order ID "
                "when it is explicitly present. Never invent an order ID."
            ),
            user_input=f"Known order_id: {order_id!r}\nCustomer message: {message}",
        )

    def propose_solution(self, context: dict[str, Any]) -> SolutionDecision:
        return self._structured_response(
            SolutionDecision,
            instructions=(
                "You are the Solution node. Propose either refund or reply_only using "
                "only supplied facts. Never exceed the paid amount or policy maximum. "
                "The deterministic Reviewer makes the final authorization decision."
            ),
            user_input=json.dumps(context, ensure_ascii=False),
        )

    def _structured_response(
        self,
        output_type: type[OutputModel],
        *,
        instructions: str,
        user_input: str,
    ) -> OutputModel:
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                response = self.client.responses.create(
                    model=self.model,
                    instructions=instructions,
                    input=user_input,
                    store=False,
                    text={
                        "format": {
                            "type": "json_schema",
                            "name": output_type.__name__,
                            "schema": output_type.model_json_schema(),
                            "strict": True,
                        }
                    },
                )
                return output_type.model_validate_json(response.output_text)
            except Exception as exc:
                last_error = exc
                if attempt + 1 < self.max_retries:
                    time.sleep(self.retry_delay_seconds * (2**attempt))
        raise ModelCallError(
            f"model call failed after {self.max_retries} attempts: {last_error}"
        ) from last_error
