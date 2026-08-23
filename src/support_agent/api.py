from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, status
from fastapi.responses import FileResponse, RedirectResponse

from .config import Settings
from .database import BusinessStore, DuplicateTicketError
from .model_client import ModelClient, OpenAIModelClient, RuleBasedModelClient
from .models import ApprovalRequest, TicketCreate, WorkflowState, WorkflowStatus
from .workflow import SupportWorkflow


def build_model_client(settings: Settings) -> ModelClient:
    if settings.model_backend == "fake":
        return RuleBasedModelClient()
    api_key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else None
    return OpenAIModelClient(
        api_key=api_key,
        model=settings.openai_model,
        max_retries=settings.model_max_retries,
    )


def create_app(
    *,
    settings: Settings | None = None,
    store: BusinessStore | None = None,
    model_client: ModelClient | None = None,
) -> FastAPI:
    app_settings = settings or Settings()
    app_store = store or BusinessStore(app_settings.database_url)
    app_model = model_client or build_model_client(app_settings)
    workflow = SupportWorkflow(
        app_store,
        app_model,
        max_tool_retries=app_settings.tool_max_retries,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        app_store.initialize()
        app_store.seed_demo_data()
        yield
        app_store.dispose()

    app = FastAPI(
        title="Support Agent API",
        version="0.2.0",
        description="Five-node support workflow with model output guardrails and resumable state.",
        lifespan=lifespan,
    )

    demo_page = Path(__file__).with_name("static") / "demo.html"

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/tickets", response_model=WorkflowState, status_code=status.HTTP_201_CREATED)
    def create_ticket(request: TicketCreate) -> WorkflowState:
        try:
            return workflow.start(
                ticket_id=request.ticket_id,
                message=request.message,
                order_id=request.order_id,
            )
        except DuplicateTicketError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @app.get("/tickets/{ticket_id}", response_model=WorkflowState)
    def get_ticket(ticket_id: str) -> WorkflowState:
        try:
            return app_store.load_checkpoint(ticket_id)
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @app.post("/tickets/{ticket_id}/resume", response_model=WorkflowState)
    def resume_ticket(ticket_id: str) -> WorkflowState:
        try:
            return workflow.resume(ticket_id)
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @app.post("/tickets/{ticket_id}/approval", response_model=WorkflowState)
    def approve_ticket(ticket_id: str, request: ApprovalRequest) -> WorkflowState:
        try:
            current = app_store.load_checkpoint(ticket_id)
            if current.status is not WorkflowStatus.WAITING_APPROVAL:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="ticket is not waiting for approval",
                )
            return workflow.resume(ticket_id, approved=request.approved)
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if app_settings.demo_mode:

        @app.get("/", include_in_schema=False)
        def demo_root() -> RedirectResponse:
            return RedirectResponse(url="/demo")

        @app.get("/demo", include_in_schema=False)
        def demo() -> FileResponse:
            return FileResponse(demo_page, media_type="text/html; charset=utf-8")

        @app.post("/demo/scenarios/idempotency", response_model=WorkflowState)
        def demo_idempotency() -> WorkflowState:
            ticket_id = f"DEMO-IDEM-{uuid4().hex[:10]}"
            app_store.inject_refund_timeout_once(f"{ticket_id}:refund")
            return workflow.start(
                ticket_id=ticket_id,
                order_id="A100",
                message="物流延迟五天，请发放补偿",
            )

    return app


app = create_app()
