from fastapi import FastAPI

from oilcode.ai_orchestrator import (
    AIOrchestrator,
    DisabledLLMClient,
    OpenAICompatibleLLMClient,
)
from oilcode.config import Settings
from oilcode.domain import (
    AIExplanation,
    ExplainOperatorErrorRequest,
    ScenarioDraftAIRequest,
    ScenarioDraftAIResponse,
    TrainingAnswer,
    TrainingQuestionRequest,
)

settings = Settings()
settings.validate_ai()
llm_client = (
    OpenAICompatibleLLMClient(
        settings.llm_gateway_url,
        api_key=settings.llm_api_key,
        timeout_s=settings.llm_timeout_s,
    )
    if settings.llm_gateway_url
    else DisabledLLMClient()
)
orchestrator = AIOrchestrator(llm_client, settings.llm_model_alias)

app = FastAPI(title="OilCode AI Orchestrator", version="0.2.0")


@app.get("/healthz")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/tasks/explain-operator-error", response_model=AIExplanation)
async def explain_operator_error(
    request: ExplainOperatorErrorRequest,
) -> AIExplanation:
    return await orchestrator.explain_operator_error(request)


@app.post("/v1/tasks/answer-training-question", response_model=TrainingAnswer)
async def answer_training_question(request: TrainingQuestionRequest) -> TrainingAnswer:
    return await orchestrator.answer_training_question(request)


@app.post("/v1/tasks/draft-scenario", response_model=ScenarioDraftAIResponse)
async def draft_scenario(request: ScenarioDraftAIRequest) -> ScenarioDraftAIResponse:
    return await orchestrator.draft_scenario(request)
