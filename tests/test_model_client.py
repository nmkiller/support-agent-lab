from __future__ import annotations

import json
from types import SimpleNamespace

from support_agent.model_client import OpenAIModelClient
from support_agent.models import TicketCategory


def test_openai_adapter_requests_strict_schema_and_validates_response() -> None:
    class FakeResponses:
        def __init__(self) -> None:
            self.request = None

        def create(self, **kwargs):
            self.request = kwargs
            return SimpleNamespace(
                output_text=json.dumps(
                    {
                        "category": "damaged",
                        "order_id": "A200",
                        "rationale": "The customer reported a broken item.",
                    }
                )
            )

    fake_responses = FakeResponses()
    fake_openai = SimpleNamespace(responses=fake_responses)
    client = OpenAIModelClient(
        api_key="test-key",
        model="test-model",
        retry_delay_seconds=0,
    )
    client._client = fake_openai

    decision = client.classify_ticket("A200商品破损", None)

    assert decision.category is TicketCategory.DAMAGED
    assert fake_responses.request["store"] is False
    response_format = fake_responses.request["text"]["format"]
    assert response_format["type"] == "json_schema"
    assert response_format["strict"] is True
