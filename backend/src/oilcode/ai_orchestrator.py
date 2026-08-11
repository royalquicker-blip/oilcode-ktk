from __future__ import annotations

import json
import logging
from typing import Any, Protocol

import httpx
from pydantic import ValidationError

from oilcode.domain import (
    AIEvidenceLink,
    AIExplanation,
    AIExplanationContent,
    ExpectedAction,
    ExplainOperatorErrorRequest,
    ScenarioDraftAIRequest,
    ScenarioDraftAIResponse,
    ScenarioDraftContent,
    TrainingAnswer,
    TrainingAnswerContent,
    TrainingQuestionRequest,
)

logger = logging.getLogger(__name__)


class LLMUnavailable(RuntimeError):
    pass


class LLMStructuredOutputError(LLMUnavailable):
    pass


class LLMClient(Protocol):
    async def complete_json(
        self,
        *,
        model_alias: str,
        system_instruction: str,
        payload: dict[str, Any],
        output_schema: dict[str, Any],
    ) -> dict[str, Any]: ...


class DisabledLLMClient:
    async def complete_json(
        self,
        *,
        model_alias: str,
        system_instruction: str,
        payload: dict[str, Any],
        output_schema: dict[str, Any],
    ) -> dict[str, Any]:
        raise LLMUnavailable("LLM gateway is not configured")


class OpenAICompatibleLLMClient:
    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        timeout_s: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        normalized = base_url.rstrip("/")
        self.endpoint = (
            f"{normalized}/chat/completions"
            if normalized.endswith("/v1")
            else f"{normalized}/v1/chat/completions"
        )
        self.api_key = api_key
        self.timeout_s = timeout_s
        self.transport = transport

    async def complete_json(
        self,
        *,
        model_alias: str,
        system_instruction: str,
        payload: dict[str, Any],
        output_schema: dict[str, Any],
    ) -> dict[str, Any]:
        messages = [
            {"role": "system", "content": system_instruction},
            {
                "role": "user",
                "content": json.dumps(payload, ensure_ascii=False),
            },
        ]
        body = {
            "model": model_alias,
            "temperature": 0,
            "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "operator_explanation",
                    "strict": True,
                    "schema": output_schema,
                },
            },
        }
        try:
            return await self._request_json(body)
        except LLMStructuredOutputError:
            compatibility_body = {
                **body,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            f"{system_instruction}\n"
                            "Верни только JSON-объект, соответствующий этой JSON Schema:\n"
                            f"{json.dumps(output_schema, ensure_ascii=False)}"
                        ),
                    },
                    messages[1],
                ],
                "response_format": {"type": "json_object"},
            }
            return await self._request_json(compatibility_body)

    async def _request_json(self, body: dict[str, Any]) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_s,
                transport=self.transport,
            ) as client:
                response = await client.post(self.endpoint, headers=headers, json=body)
                response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 400:
                raise LLMStructuredOutputError(
                    "LLM gateway rejected strict structured output"
                ) from exc
            raise LLMUnavailable("LLM gateway request failed") from exc
        except httpx.HTTPError as exc:
            raise LLMUnavailable("LLM gateway request failed") from exc

        try:
            choice = response.json()["choices"][0]
            if choice.get("finish_reason") == "error":
                raise LLMStructuredOutputError("LLM provider failed to generate structured output")
            content = choice["message"]["content"]
            if isinstance(content, dict):
                return content
            return json.loads(content)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise LLMStructuredOutputError(
                "LLM gateway returned invalid structured output"
            ) from exc


SYSTEM_INSTRUCTION = """
Ты — модуль объяснения результатов учебного тренажёра ЭЛОУ-АВТ.
Объясняй только ошибки, уже обнаруженные детерминированным оценщиком.
Не назначай и не меняй итоговый балл. Не предлагай команды реальной установке.
Используй только факты из входного payload и только source_id из evidence_catalog.
Не придумывай регламент, численные пределы, события или последствия.
Если данных недостаточно, прямо укажи это и снизь confidence.
Верни только JSON, соответствующий переданной JSON Schema.
""".strip()

QUESTION_SYSTEM_INSTRUCTION = """
Ты — виртуальный учебный инструктор КТК ЭЛОУ-АВТ.
Отвечай только на основании evidence_catalog и текущего состояния тренажёра.
Не выдавай ответ как команду для реальной установки и не дополняй отсутствующий регламент.
Каждый технологический вывод подкрепи разрешённым source_id.
Если данных недостаточно, прямо скажи об этом и снизь confidence.
Верни только JSON, соответствующий переданной JSON Schema.
""".strip()

SCENARIO_SYSTEM_INSTRUCTION = """
Ты создаёшь только черновик учебного сценария КТК ЭЛОУ-АВТ.
Используй исключительно allowed_actions и allowed_disturbances из запроса.
Не придумывай ссылки на регламент: source_refs задаёт методолог.
Сложность junior означает одну очевидную неисправность, middle — две связанные,
experienced — цепочку до четырёх событий с неочевидной первопричиной.
Черновик не публикуется автоматически и должен пройти schema/safety validation и two-person review.
Верни только JSON, соответствующий переданной JSON Schema.
""".strip()


class AIOrchestrator:
    policy_version = "explain-operator-error@1"

    def __init__(self, llm_client: LLMClient, model_alias: str) -> None:
        self.llm_client = llm_client
        self.model_alias = model_alias

    async def explain_operator_error(self, request: ExplainOperatorErrorRequest) -> AIExplanation:
        evidence_catalog = self._evidence_catalog(request)
        payload = request.model_dump(mode="json")
        payload["evidence_catalog"] = [item.model_dump() for item in evidence_catalog]
        try:
            raw = await self.llm_client.complete_json(
                model_alias=self.model_alias,
                system_instruction=SYSTEM_INSTRUCTION,
                payload=payload,
                output_schema=AIExplanationContent.model_json_schema(),
            )
            content = AIExplanationContent.model_validate(raw)
            allowed_sources = {item.source_id for item in evidence_catalog}
            if any(item.source_id not in allowed_sources for item in content.evidence):
                raise ValueError("LLM cited evidence outside the allowlist")
            return AIExplanation(
                **content.model_dump(),
                request_id=request.request_id,
                provider="llm",
                model_alias=self.model_alias,
                policy_version=self.policy_version,
            )
        except (LLMUnavailable, ValidationError, ValueError) as exc:
            logger.warning(
                "AI explanation fallback",
                extra={"request_id": str(request.request_id), "reason": type(exc).__name__},
            )
            return self._fallback(request, evidence_catalog)

    def _evidence_catalog(self, request: ExplainOperatorErrorRequest) -> list[AIEvidenceLink]:
        evidence = [
            AIEvidenceLink(
                source_id=f"assessor:{request.assessor_version}",
                fact="; ".join(request.errors),
            ),
            AIEvidenceLink(
                source_id=f"scenario:{request.scenario_id}",
                fact=(
                    f"{request.scenario_title}. Утверждённый источник: "
                    f"{request.scenario_source_ref}"
                ),
            ),
            AIEvidenceLink(
                source_id=f"metrics:{request.assessor_version}",
                fact=request.performance_metrics.model_dump_json(),
            ),
        ]
        evidence.extend(
            AIEvidenceLink(
                source_id=f"event:{index}",
                fact=f"t={event.at_s:g} с, действие={event.action}, значение={event.value}",
            )
            for index, event in enumerate(request.timeline)
        )
        return evidence

    def _fallback(
        self,
        request: ExplainOperatorErrorRequest,
        evidence_catalog: list[AIEvidenceLink],
    ) -> AIExplanation:
        sequence = [f"{item.action}: {item.rationale}" for item in request.expected_actions] or [
            "Повторить утверждённый алгоритм сценария под контролем инструктора."
        ]
        return AIExplanation(
            request_id=request.request_id,
            provider="deterministic_fallback",
            model_alias=self.model_alias,
            policy_version=self.policy_version,
            summary="Детерминированный оценщик выявил: " + "; ".join(request.errors),
            consequences=[
                "Технологическая цель сценария не подтверждена; конкретные последствия "
                "должен проверить инструктор по утверждённому регламенту."
            ],
            correct_sequence=sequence,
            evidence=evidence_catalog[:2],
            confidence=1.0,
        )

    async def answer_training_question(self, request: TrainingQuestionRequest) -> TrainingAnswer:
        payload = request.model_dump(mode="json")
        allowed_sources = {item.source_id for item in request.knowledge}
        try:
            raw = await self.llm_client.complete_json(
                model_alias=self.model_alias,
                system_instruction=QUESTION_SYSTEM_INSTRUCTION,
                payload=payload,
                output_schema=TrainingAnswerContent.model_json_schema(),
            )
            content = TrainingAnswerContent.model_validate(raw)
            if any(item.source_id not in allowed_sources for item in content.evidence):
                raise ValueError("LLM cited knowledge outside the allowlist")
            return TrainingAnswer(
                **content.model_dump(),
                request_id=request.request_id,
                provider="llm",
                model_alias=self.model_alias,
            )
        except (LLMUnavailable, ValidationError, ValueError) as exc:
            logger.warning(
                "AI training answer fallback",
                extra={"request_id": str(request.request_id), "reason": type(exc).__name__},
            )
            facts = [item.fact for item in request.knowledge[:3]]
            return TrainingAnswer(
                request_id=request.request_id,
                provider="deterministic_fallback",
                model_alias=self.model_alias,
                answer=(
                    "LLM недоступна или её ответ не прошёл проверку. "
                    "По утверждённой базе: " + " ".join(facts)
                ),
                evidence=request.knowledge[:3],
                follow_up=["Уточните вопрос или добавьте утверждённый раздел регламента."],
                confidence=0.45,
            )

    async def draft_scenario(self, request: ScenarioDraftAIRequest) -> ScenarioDraftAIResponse:
        try:
            raw = await self.llm_client.complete_json(
                model_alias=self.model_alias,
                system_instruction=SCENARIO_SYSTEM_INSTRUCTION,
                payload=request.model_dump(mode="json"),
                output_schema=ScenarioDraftContent.model_json_schema(),
            )
            content = ScenarioDraftContent.model_validate(raw)
            self._validate_scenario_draft(content, request)
            provider = "llm"
        except (LLMUnavailable, ValidationError, ValueError) as exc:
            logger.warning(
                "AI scenario draft fallback",
                extra={"request_id": str(request.request_id), "reason": type(exc).__name__},
            )
            content = self._fallback_scenario_draft(request)
            provider = "deterministic_fallback"
        return ScenarioDraftAIResponse(
            request_id=request.request_id,
            content=content,
            provider=provider,
            model_alias=self.model_alias,
        )

    @staticmethod
    def _validate_scenario_draft(
        content: ScenarioDraftContent, request: ScenarioDraftAIRequest
    ) -> None:
        allowed_actions = set(request.allowed_actions)
        allowed_disturbances = set(request.allowed_disturbances)
        if any(item.action not in allowed_actions for item in content.expected_actions):
            raise ValueError("scenario draft contains unsupported action")
        if any(item.type not in allowed_disturbances for item in content.disturbances):
            raise ValueError("scenario draft contains unsupported disturbance")
        if len(content.disturbances) > request.fault_count:
            raise ValueError("scenario draft exceeds requested fault count")

    @staticmethod
    def _fallback_scenario_draft(request: ScenarioDraftAIRequest) -> ScenarioDraftContent:
        disturbance_count = min(request.fault_count, len(request.allowed_disturbances))
        disturbances = [
            {
                "at_s": 10 + index * 20,
                "type": item,
            }
            for index, item in enumerate(request.allowed_disturbances[:disturbance_count])
        ]
        action_names = [
            item
            for item in (
                "acknowledge_alarm",
                "verify_instrument",
                "notify_instructor",
                "set_feed",
                "set_furnace_fuel",
            )
            if item in request.allowed_actions
        ]
        actions = [
            ExpectedAction(
                action=action,
                max_delay_s=30 + index * 30,
                competency=("diagnostics" if action == "verify_instrument" else "process_control"),
                rationale="Черновой шаг требует проверки и уточнения методологом по регламенту.",
                direction="decrease" if action in {"set_feed", "set_furnace_fuel"} else None,
            )
            for index, action in enumerate(action_names)
        ]
        return ScenarioDraftContent(
            title=f"Черновик: {request.incident_description[:100]}",
            description=request.incident_description,
            disturbances=disturbances,
            expected_actions=actions,
            forbidden_actions=["emergency_shutdown"]
            if "emergency_shutdown" in request.allowed_actions
            else [],
            success_conditions={},
            tags=[request.difficulty.value, *request.target_competencies[:4]],
            rationale=(
                "LLM-черновик недоступен; создан безопасный каркас. "
                "Численные критерии и порядок действий должны подтвердить два эксперта."
            ),
        )
