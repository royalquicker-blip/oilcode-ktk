from __future__ import annotations

import httpx

from oilcode.assessment import assess
from oilcode.domain import (
    AIExplanation,
    AssessmentReport,
    AssessmentRequest,
    ExplainOperatorErrorRequest,
    ScenarioDraftAIRequest,
    ScenarioDraftAIResponse,
    SimulationStepRequest,
    SimulationStepResponse,
    TrainingAnswer,
    TrainingQuestionRequest,
)
from oilcode.simulation import simulate_step


class SimClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url

    async def step(self, request: SimulationStepRequest) -> SimulationStepResponse:
        if self.base_url == "local://":
            return simulate_step(request)
        async with httpx.AsyncClient(base_url=self.base_url, timeout=2.0) as client:
            response = await client.post("/v1/step", json=request.model_dump(mode="json"))
            response.raise_for_status()
            return SimulationStepResponse.model_validate(response.json())


class AssessorClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url

    async def assess(self, request: AssessmentRequest) -> AssessmentReport:
        if self.base_url == "local://":
            return assess(request)
        async with httpx.AsyncClient(base_url=self.base_url, timeout=5.0) as client:
            response = await client.post("/v1/assess", json=request.model_dump(mode="json"))
            response.raise_for_status()
            return AssessmentReport.model_validate(response.json())


class AIClient:
    def __init__(self, base_url: str, model_alias: str = "explanation-small") -> None:
        self.base_url = base_url
        self.model_alias = model_alias

    async def explain_operator_error(self, request: ExplainOperatorErrorRequest) -> AIExplanation:
        if self.base_url == "local://":
            from oilcode.ai_orchestrator import AIOrchestrator, DisabledLLMClient

            orchestrator = AIOrchestrator(DisabledLLMClient(), self.model_alias)
            return await orchestrator.explain_operator_error(request)
        async with httpx.AsyncClient(base_url=self.base_url, timeout=20.0) as client:
            response = await client.post(
                "/v1/tasks/explain-operator-error",
                json=request.model_dump(mode="json"),
            )
            response.raise_for_status()
            return AIExplanation.model_validate(response.json())

    async def answer_training_question(self, request: TrainingQuestionRequest) -> TrainingAnswer:
        if self.base_url == "local://":
            from oilcode.ai_orchestrator import AIOrchestrator, DisabledLLMClient

            orchestrator = AIOrchestrator(DisabledLLMClient(), self.model_alias)
            return await orchestrator.answer_training_question(request)
        async with httpx.AsyncClient(base_url=self.base_url, timeout=20.0) as client:
            response = await client.post(
                "/v1/tasks/answer-training-question",
                json=request.model_dump(mode="json"),
            )
            response.raise_for_status()
            return TrainingAnswer.model_validate(response.json())

    async def draft_scenario(self, request: ScenarioDraftAIRequest) -> ScenarioDraftAIResponse:
        if self.base_url == "local://":
            from oilcode.ai_orchestrator import AIOrchestrator, DisabledLLMClient

            orchestrator = AIOrchestrator(DisabledLLMClient(), self.model_alias)
            return await orchestrator.draft_scenario(request)
        async with httpx.AsyncClient(base_url=self.base_url, timeout=30.0) as client:
            response = await client.post(
                "/v1/tasks/draft-scenario",
                json=request.model_dump(mode="json"),
            )
            response.raise_for_status()
            return ScenarioDraftAIResponse.model_validate(response.json())
