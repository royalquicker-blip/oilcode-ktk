import json
from typing import Any
from uuid import uuid4

import httpx

from oilcode.ai_orchestrator import (
    AIOrchestrator,
    DisabledLLMClient,
    OpenAICompatibleLLMClient,
)
from oilcode.domain import (
    AIEventEvidence,
    AIExpectedActionEvidence,
    AIExplanationContent,
    ExplainOperatorErrorRequest,
    ScenarioDifficulty,
    ScenarioDraftAIRequest,
    TrainingQuestionRequest,
)


def test_structured_output_schema_forbids_additional_properties() -> None:
    schema = AIExplanationContent.model_json_schema()

    assert schema["additionalProperties"] is False
    assert schema["$defs"]["AIEvidenceLink"]["additionalProperties"] is False


async def test_openai_client_retries_with_json_object_for_compatible_models() -> None:
    request_formats: list[str] = []
    valid_content = {
        "summary": "Оператор пропустил действие.",
        "consequences": ["Целевое состояние не подтверждено."],
        "correct_sequence": ["Снизить подачу."],
        "evidence": [{"source_id": "assessor:test", "fact": "Пропуск."}],
        "confidence": 0.8,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        request_formats.append(body["response_format"]["type"])
        if len(request_formats) == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "error",
                            "message": {"content": "invalid"},
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(valid_content)},
                    }
                ]
            },
        )

    client = OpenAICompatibleLLMClient(
        "https://llm.example/v1",
        transport=httpx.MockTransport(handler),
    )

    result = await client.complete_json(
        model_alias="qwen/test",
        system_instruction="Return JSON.",
        payload={"errors": ["test"]},
        output_schema=AIExplanationContent.model_json_schema(),
    )

    assert result == valid_content
    assert request_formats == ["json_schema", "json_object"]


def _request() -> ExplainOperatorErrorRequest:
    return ExplainOperatorErrorRequest(
        session_id=uuid4(),
        scenario_id="EMR-01",
        scenario_title="Рост давления колонны",
        scenario_source_ref="Регламент 7.1",
        assessor_version="outcome-effectiveness-2",
        errors=["Пропущено действие: set_feed"],
        timeline=[AIEventEvidence(at_s=1.0, action="acknowledge_alarm")],
        expected_actions=[
            AIExpectedActionEvidence(
                action="set_feed",
                rationale="Снизить поступление сырья.",
                max_delay_s=30,
            )
        ],
    )


class StaticLLMClient:
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response

    async def complete_json(self, **_: Any) -> dict[str, Any]:
        return self.response


async def test_valid_grounded_llm_explanation_is_returned() -> None:
    orchestrator = AIOrchestrator(
        StaticLLMClient(
            {
                "summary": "Оператор не снизил подачу сырья.",
                "consequences": ["Целевое состояние не подтверждено."],
                "correct_sequence": ["Снизить поступление сырья."],
                "evidence": [
                    {
                        "source_id": "assessor:outcome-effectiveness-2",
                        "fact": "Оценщик зарегистрировал пропуск действия.",
                    }
                ],
                "confidence": 0.9,
            }
        ),
        "explanation-small",
    )

    explanation = await orchestrator.explain_operator_error(_request())

    assert explanation.provider == "llm"
    assert explanation.confidence == 0.9
    assert explanation.evidence[0].source_id.startswith("assessor:")


async def test_unknown_evidence_source_forces_deterministic_fallback() -> None:
    orchestrator = AIOrchestrator(
        StaticLLMClient(
            {
                "summary": "Непроверенное объяснение.",
                "consequences": ["Непроверенное последствие."],
                "correct_sequence": ["Непроверенный алгоритм."],
                "evidence": [{"source_id": "internet:unknown", "fact": "Нет в контексте."}],
                "confidence": 0.99,
            }
        ),
        "explanation-small",
    )

    explanation = await orchestrator.explain_operator_error(_request())

    assert explanation.provider == "deterministic_fallback"
    assert all(not item.source_id.startswith("internet:") for item in explanation.evidence)


async def test_disabled_gateway_returns_deterministic_fallback() -> None:
    explanation = await AIOrchestrator(
        DisabledLLMClient(), "explanation-small"
    ).explain_operator_error(_request())

    assert explanation.provider == "deterministic_fallback"
    assert explanation.correct_sequence == ["set_feed: Снизить поступление сырья."]


async def test_training_question_rejects_unapproved_evidence() -> None:
    orchestrator = AIOrchestrator(
        StaticLLMClient(
            {
                "answer": "Непроверенный ответ.",
                "evidence": [{"source_id": "internet:unknown", "fact": "Нет в базе."}],
                "follow_up": [],
                "confidence": 0.99,
            }
        ),
        "explanation-small",
    )
    request = TrainingQuestionRequest(
        question="Почему растёт давление?",
        knowledge=[{"source_id": "scenario:EMR-05", "fact": "Проверить систему охлаждения."}],
    )

    answer = await orchestrator.answer_training_question(request)

    assert answer.provider == "deterministic_fallback"
    assert answer.evidence[0].source_id == "scenario:EMR-05"


async def test_invalid_generated_scenario_falls_back_to_supported_dsl() -> None:
    orchestrator = AIOrchestrator(
        StaticLLMClient(
            {
                "title": "Неподдерживаемый сценарий",
                "description": "LLM вызвала несуществующее воздействие на модель.",
                "kind": "emergency",
                "disturbances": [{"at_s": 10, "type": "unknown_fault"}],
                "expected_actions": [
                    {
                        "action": "unknown_action",
                        "rationale": "Не поддерживается.",
                        "max_delay_s": 30,
                    }
                ],
                "forbidden_actions": [],
                "success_conditions": {},
                "tags": [],
                "rationale": "test",
            }
        ),
        "scenario-draft",
    )
    request = ScenarioDraftAIRequest(
        incident_description="Потеря охлаждения с ростом давления колонны.",
        difficulty=ScenarioDifficulty.JUNIOR,
        source_refs=["Утверждённый регламент 1"],
        fault_count=1,
        allowed_actions=["acknowledge_alarm", "verify_instrument"],
        allowed_disturbances=["cooling_loss"],
    )

    result = await orchestrator.draft_scenario(request)

    assert result.provider == "deterministic_fallback"
    assert result.content.disturbances[0].type == "cooling_loss"
    assert all(item.action in request.allowed_actions for item in result.content.expected_actions)
